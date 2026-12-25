import Foundation

/// What the user pairs: where the bridge is, the secret, and the certificate it has (docs/phone.md).
struct Config: Equatable {
    var host = ""
    var port = 4455
    var token = ""
    /// SHA-256 of the bridge's certificate, hex; empty = the system's trust store decides.
    var fingerprint = ""
    var tls = true

    static let defaultPort = 4455

    var isValid: Bool { !host.isEmpty && (1...65535).contains(port) && token.count >= 8 }

    var baseURL: URL? {
        var c = URLComponents()
        c.scheme = tls ? "https" : "http"
        c.host = host
        c.port = port
        return c.url
    }

    // MARK: stored in UserDefaults (the app's sandbox; the token only lets someone move the car on your screen)

    static func load() -> Config {
        let d = UserDefaults.standard
        var c = Config()
        c.host = d.string(forKey: "host") ?? ""
        c.port = d.object(forKey: "port") as? Int ?? defaultPort
        c.token = d.string(forKey: "token") ?? ""
        c.fingerprint = d.string(forKey: "fp") ?? ""
        c.tls = d.object(forKey: "tls") as? Bool ?? true
        return c
    }

    func save() {
        let d = UserDefaults.standard
        d.set(host, forKey: "host")
        d.set(port, forKey: "port")
        d.set(token, forKey: "token")
        d.set(fingerprint, forKey: "fp")
        d.set(tls, forKey: "tls")
    }

    /// A random id of this install, so the bridge can tell phones apart.
    static var deviceId: String {
        let d = UserDefaults.standard
        if let id = d.string(forKey: "dev") { return id }
        let id = "ios-" + UUID().uuidString.prefix(8).lowercased()
        d.set(id, forKey: "dev")
        return id
    }

    /// The pairing link from `./tesla phone`: teslaphone://pair?host=&port=&token=&fp= (or tls=0), or the
    /// web page's https://HOST:PORT/#t=TOKEN (no fingerprint there: the old one is kept for the same host).
    static func parse(link text: String, old: Config?) -> Config? {
        guard let url = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)),
              let scheme = url.scheme?.lowercased() else { return nil }
        var c = Config()
        switch scheme {
        case "teslaphone":
            let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
            func value(_ name: String) -> String? { items.first { $0.name == name }?.value }
            guard let host = value("host"), let token = value("token") else { return nil }
            c.host = host
            c.token = token
            c.port = Int(value("port") ?? "") ?? defaultPort
            c.fingerprint = value("fp") ?? ""
            c.tls = value("tls") != "0"
        case "https", "http":
            guard let host = url.host, let fragment = url.fragment else { return nil }
            let parts = fragment.split(separator: "&").map(String.init)
            guard let t = parts.first(where: { $0.hasPrefix("t=") }) else { return nil }
            c.host = host
            c.token = String(t.dropFirst(2))
            c.port = url.port ?? defaultPort
            c.tls = scheme == "https"
            if let old = old, old.host == host { c.fingerprint = old.fingerprint }
        default:
            return nil
        }
        return c
    }
}
