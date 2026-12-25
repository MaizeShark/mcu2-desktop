package dev.teslamcu.phone

import android.Manifest
import android.app.Activity
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast

/** Settings (host, port, token, certificate fingerprint) and Start/Stop. No other screens. */
class MainActivity : Activity() {
    private lateinit var host: EditText
    private lateinit var port: EditText
    private lateinit var token: EditText
    private lateinit var fingerprint: EditText
    private lateinit var tls: CheckBox
    private lateinit var status: TextView
    private lateinit var toggle: Button

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val cfg = Config.load(this)
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }
        fun label(text: String) = TextView(this).apply { this.text = text; setPadding(0, dp(12), 0, 0) }.also { column.addView(it) }
        fun field(value: String, hint: String, type: Int = InputType.TYPE_CLASS_TEXT) = EditText(this).apply {
            setText(value); this.hint = hint; inputType = type or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS; setSingleLine()
        }.also { column.addView(it) }

        column.addView(TextView(this).apply { text = "Position to the car PC"; textSize = 22f })
        label("Pairing link (./tesla phone prints it)")
        val link = field("", "teslaphone://pair?host=...")
        column.addView(Button(this).apply {
            text = "Use the link above / paste from the clipboard"
            setOnClickListener {
                val clip = (getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).primaryClip?.getItemAt(0)?.text?.toString()
                val text = link.text.toString().ifBlank { clip ?: "" }
                val parsed = Config.parseLink(text, readConfig())
                if (parsed == null) toast("No pairing link found") else { show(parsed); link.setText("") }
            }
        })
        label("Host (this PC's address)")
        host = field(cfg.host, "192.168.x.y", InputType.TYPE_TEXT_VARIATION_URI)
        label("Port")
        port = field(cfg.port.toString(), "4455", InputType.TYPE_CLASS_NUMBER)
        label("Token")
        token = field(cfg.token, "from ./tesla phone", InputType.TYPE_TEXT_VARIATION_PASSWORD)
        label("Certificate SHA-256 (empty: the system's trust store)")
        fingerprint = field(cfg.fingerprint, "from the pairing link")
        tls = CheckBox(this).apply { text = "HTTPS (switch off only for a cable or a network you trust)"; isChecked = cfg.tls }
        column.addView(tls)
        column.addView(Button(this).apply { text = "Test the connection"; setOnClickListener { test() } })
        toggle = Button(this).apply { setOnClickListener { toggle() } }
        column.addView(toggle)
        status = TextView(this).apply { setPadding(0, dp(16), 0, 0); textSize = 16f }
        column.addView(status)
        column.addView(TextView(this).apply {
            setPadding(0, dp(16), 0, 0)
            text = "While it runs, a notification shows. Android may stop it on some phones " +
                "(battery saving): then set this app to \"Unrestricted\" in the battery settings."
        })
        setContentView(ScrollView(this).apply { addView(column, ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT) })
        handleIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        val data = intent?.dataString ?: return
        Config.parseLink(data, readConfig())?.let { show(it); toast("Paired with ${it.host}") }
    }

    override fun onResume() {
        super.onResume()
        Status.listener = ::refresh
        refresh()
    }

    override fun onPause() {
        Status.listener = null
        super.onPause()
    }

    private fun refresh() {
        status.text = Status.text
        toggle.text = if (Status.running) "Stop" else "Start"
    }

    private fun readConfig() = Config(
        host.text.toString().trim(), port.text.toString().toIntOrNull() ?: Config.DEFAULT_PORT,
        token.text.toString().trim(), fingerprint.text.toString().trim(), tls.isChecked,
    )

    private fun show(c: Config) {
        host.setText(c.host); port.setText(c.port.toString()); token.setText(c.token)
        fingerprint.setText(c.fingerprint); tls.isChecked = c.tls
    }

    private fun test() {
        val cfg = readConfig()
        if (!cfg.valid) { toast("Host, port and token first"); return }
        status.text = "Testing..."
        Thread {
            val outcome = Http.test(cfg)
            runOnUiThread { status.text = outcome.text }
        }.start()
    }

    private fun toggle() {
        if (Status.running) {
            startService(Intent(this, LocationService::class.java).setAction(LocationService.ACTION_STOP))
            return
        }
        val cfg = readConfig()
        if (!cfg.valid) { toast("Host, port and token first (or use the pairing link)"); return }
        cfg.save(this)
        val needed = buildList {
            add(Manifest.permission.ACCESS_FINE_LOCATION)
            if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
        }.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (needed.isNotEmpty()) {
            requestPermissions(needed.toTypedArray() + Manifest.permission.ACCESS_COARSE_LOCATION, 1)
            return
        }
        startForegroundService(Intent(this, LocationService::class.java))
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
            // the notification permission may be refused: the service still runs, only its notification is hidden
            startForegroundService(Intent(this, LocationService::class.java))
        } else {
            toast("Precise location is needed")
        }
    }

    private fun toast(text: String) = Toast.makeText(this, text, Toast.LENGTH_LONG).show()
    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
}
