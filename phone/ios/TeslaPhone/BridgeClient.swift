import CryptoKit
import Foundation

/// One session to the bridge. With a fingerprint it trusts exactly that self-signed certificate
/// (the pairing link has it); without, the system's trust store decides.
final class BridgeClient: NSObject, URLSessionDelegate {
    private let config: Config
    private var session: URLSession!

    init(config: Config) {
        self.config = config
        super.init()
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 8
        c.waitsForConnectivity = false
        c.urlCache = nil
        session = URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }

    deinit { session.invalidateAndCancel() }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        guard space.authenticationMethod == NSURLAuthenticationMethodServerTrust, let trust = space.serverTrust,
              !config.fingerprint.isEmpty else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate], let leaf = chain.first else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        let der = SecCertificateCopyData(leaf) as Data
        let got = SHA256.hash(data: der).map { String(format: "%02X", $0) }.joined()
        let want = config.fingerprint.replacingOccurrences(of: ":", with: "").uppercased()
        if got == want {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.cancelAuthenticationChallenge, nil)
        }
    }

    /// (HTTP status, body) or an error text.
    func call(_ method: String, _ path: String, body: Data?, completion: @escaping (Int?, Data?, String?) -> Void) {
        guard let base = config.baseURL, let url = URL(string: path, relativeTo: base) else {
            completion(nil, nil, "bad address")
            return
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("Bearer " + config.token, forHTTPHeaderField: "Authorization")
        if let body = body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        session.dataTask(with: request) { data, response, error in
            if let error = error {
                completion(nil, nil, error.localizedDescription)
            } else {
                completion((response as? HTTPURLResponse)?.statusCode, data, nil)
            }
        }.resume()
    }

    func test(completion: @escaping (Bool, String) -> Void) {
        call("GET", "/api/v1/status", body: nil) { code, data, error in
            switch code {
            case 200?:
                let car = ((try? JSONSerialization.jsonObject(with: data ?? Data())) as? [String: Any])?["car"] as? String
                completion(true, "connected to the bridge (\(car ?? "?"))")
            case 401?: completion(false, "the bridge refuses the token (pair again)")
            case 429?: completion(false, "too many wrong tokens, wait a minute")
            case let c?: completion(false, "HTTP \(c)")
            case nil: completion(false, error ?? "no answer")
            }
        }
    }
}

/// Sends the newest fix; one that has not gone yet when a newer arrives is dropped (docs/phone.md:
/// no backlog). After an error: 1, 2, 4, 8, then every 10 s; meanwhile the newest fix is kept.
final class FixSender {
    private let client: BridgeClient
    private let queue = DispatchQueue(label: "fix-sender")
    private var pending: Data?
    private var inFlight = false
    private var waiting = false
    private var backoff: TimeInterval = 0
    var report: ((Bool, String) -> Void)?

    init(config: Config) { client = BridgeClient(config: config) }

    func submit(_ body: Data) {
        queue.async {
            self.pending = body
            self.pump()
        }
    }

    private func pump() {
        guard !inFlight, !waiting, let body = pending else { return }
        pending = nil
        inFlight = true
        client.call("POST", "/api/v1/fix", body: body) { code, data, error in
            self.queue.async { self.finish(code, data, error) }
        }
    }

    private func finish(_ code: Int?, _ data: Data?, _ error: String?) {
        inFlight = false
        switch code {
        case 200?:
            backoff = 0
            let j = (try? JSONSerialization.jsonObject(with: data ?? Data())) as? [String: Any] ?? [:]
            if j["used"] as? Bool == true {
                report?(true, "sent, the car shows \(j["speed_ui"] ?? "?") \(j["units"] as? String ?? "")")
            } else {
                report?(true, "not used: \(j["reason"] as? String ?? "?")")
            }
        case 401?:
            retry(5, "the bridge refuses the token (pair again)")
        case 429?:
            retry(5, "too many requests")
        default:
            let next = backoff == 0 ? 1 : min(backoff * 2, 10)
            retry(next, (error ?? "HTTP \(code ?? 0)") + ", retrying in \(Int(next)) s")
        }
        if !waiting { pump() }
    }

    private func retry(_ seconds: TimeInterval, _ text: String) {
        backoff = seconds
        waiting = true
        report?(false, text)
        queue.asyncAfter(deadline: .now() + seconds) {
            self.waiting = false
            self.pump()
        }
    }
}
