package dev.teslamcu.phone

import android.content.Context
import android.net.Uri

/** What the user pairs: where the bridge is, the secret, and the certificate it has (docs/phone.md). */
data class Config(
    val host: String,
    val port: Int,
    val token: String,
    /** SHA-256 of the bridge's certificate, hex; empty = the system's trust store decides. */
    val fingerprint: String,
    val tls: Boolean,
) {
    val valid get() = host.isNotBlank() && port in 1..65535 && token.length >= 8
    val baseUrl get() = "${if (tls) "https" else "http"}://$host:$port"

    fun save(context: Context) {
        prefs(context).edit()
            .putString("host", host).putInt("port", port).putString("token", token)
            .putString("fp", fingerprint).putBoolean("tls", tls).apply()
    }

    companion object {
        const val DEFAULT_PORT = 4455

        private fun prefs(context: Context) = context.getSharedPreferences("config", Context.MODE_PRIVATE)

        fun load(context: Context): Config {
            val p = prefs(context)
            return Config(
                p.getString("host", "") ?: "", p.getInt("port", DEFAULT_PORT), p.getString("token", "") ?: "",
                p.getString("fp", "") ?: "", p.getBoolean("tls", true),
            )
        }

        /** A random id of this install, so the bridge can tell phones apart. */
        fun deviceId(context: Context): String {
            val p = prefs(context)
            return p.getString("dev", null) ?: ("android-" + java.util.UUID.randomUUID().toString().take(8)).also {
                p.edit().putString("dev", it).apply()
            }
        }

        /** The pairing link from `./tesla phone`: teslaphone://pair?host=&port=&token=&fp= or the
         *  web page's https://HOST:PORT/#t=TOKEN (no fingerprint: the old one is kept by the caller). */
        fun parseLink(text: String, old: Config?): Config? {
            val uri = try { Uri.parse(text.trim()) } catch (e: Exception) { return null }
            return when (uri.scheme) {
                "teslaphone" -> {
                    val host = uri.getQueryParameter("host") ?: return null
                    val token = uri.getQueryParameter("token") ?: return null
                    Config(
                        host, uri.getQueryParameter("port")?.toIntOrNull() ?: DEFAULT_PORT, token,
                        uri.getQueryParameter("fp") ?: "", uri.getQueryParameter("tls") != "0",
                    )
                }
                "https", "http" -> {
                    val host = uri.host ?: return null
                    val token = (uri.fragment ?: "").split("&").firstOrNull { it.startsWith("t=") }?.drop(2) ?: return null
                    Config(
                        host, if (uri.port > 0) uri.port else DEFAULT_PORT, token,
                        if (old != null && old.host == host) old.fingerprint else "", uri.scheme == "https",
                    )
                }
                else -> null
            }
        }
    }
}
