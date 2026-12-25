package dev.teslamcu.phone

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager

/** Trusts exactly the bridge's self-signed certificate: the SHA-256 from the pairing link. */
object Pinning {
    fun sha256Hex(der: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(der).joinToString("") { "%02X".format(it) }

    fun factory(fingerprint: String): SSLSocketFactory {
        val want = fingerprint.replace(":", "").uppercase()
        val tm = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) =
                throw CertificateException("no client certificates")

            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                val got = sha256Hex(chain[0].encoded)
                if (got != want) throw CertificateException("certificate $got is not the paired one")
            }

            override fun getAcceptedIssuers() = arrayOf<X509Certificate>()
        }
        val ctx = SSLContext.getInstance("TLS")
        ctx.init(null, arrayOf(tm), null)
        return ctx.socketFactory
    }
}

/** The result of one request, for the screen and the notification. */
data class Outcome(val ok: Boolean, val text: String)

object Http {
    /** One request to the bridge; the pinned certificate stands in for the host name check. */
    fun call(cfg: Config, method: String, path: String, body: String?): Pair<Int, String> {
        val conn = URL(cfg.baseUrl + path).openConnection() as HttpURLConnection
        try {
            if (conn is HttpsURLConnection && cfg.fingerprint.isNotBlank()) {
                conn.sslSocketFactory = Pinning.factory(cfg.fingerprint)
                conn.hostnameVerifier = javax.net.ssl.HostnameVerifier { _, _ -> true }
            }
            conn.requestMethod = method
            conn.connectTimeout = 5000
            conn.readTimeout = 8000
            conn.setRequestProperty("Authorization", "Bearer " + cfg.token)
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json")
                conn.outputStream.use { it.write(body.toByteArray()) }
            }
            val code = conn.responseCode
            val stream = if (code < 400) conn.inputStream else conn.errorStream
            return code to (stream?.bufferedReader()?.use { it.readText() } ?: "")
        } finally {
            conn.disconnect()
        }
    }

    fun test(cfg: Config): Outcome = try {
        val (code, text) = call(cfg, "GET", "/api/v1/status", null)
        when (code) {
            200 -> Outcome(true, "connected to the bridge (" + JSONObject(text).optString("car", "?") + ")")
            401 -> Outcome(false, "the bridge refuses the token (pair again)")
            429 -> Outcome(false, "too many wrong tokens, wait a minute")
            else -> Outcome(false, "HTTP $code")
        }
    } catch (e: Exception) {
        Outcome(false, e.message ?: e.javaClass.simpleName)
    }
}

/**
 * Sends the newest fix; an older one that has not gone yet is dropped (docs/phone.md: no backlog).
 * After an error: 1, 2, 4, 8, then every 10 s, meanwhile the newest fix is kept.
 */
class Sender(private val cfg: Config, private val report: (Outcome) -> Unit) {
    private val queue = ArrayBlockingQueue<String>(1)
    @Volatile private var running = true
    private val thread = Thread(::loop, "fix-sender")

    fun start() = thread.start()

    fun stop() {
        running = false
        thread.interrupt()
    }

    fun submit(json: String) {
        queue.clear()
        queue.offer(json)
    }

    private fun loop() {
        var backoff = 0L
        while (running) {
            val body = try { queue.poll(1, TimeUnit.SECONDS) } catch (e: InterruptedException) { return } ?: continue
            try {
                val (code, text) = Http.call(cfg, "POST", "/api/v1/fix", body)
                when (code) {
                    200 -> {
                        backoff = 0
                        val j = JSONObject(text)
                        report(
                            if (j.optBoolean("used")) Outcome(true, "sent, the car shows ${j.optInt("speed_ui")} ${j.optString("units")}")
                            else Outcome(true, "not used: " + j.optString("reason")),
                        )
                    }
                    401 -> { backoff = 5; report(Outcome(false, "the bridge refuses the token (pair again)")) }
                    429 -> { backoff = 5; report(Outcome(false, "too many requests")) }
                    else -> throw java.io.IOException("HTTP $code")
                }
            } catch (e: Exception) {
                if (!running) return
                backoff = if (backoff == 0L) 1 else minOf(backoff * 2, 10)
                report(Outcome(false, (e.message ?: e.javaClass.simpleName) + ", retrying in $backoff s"))
            }
            if (backoff > 0) {
                try { Thread.sleep(backoff * 1000) } catch (e: InterruptedException) { return }
            }
        }
    }
}
