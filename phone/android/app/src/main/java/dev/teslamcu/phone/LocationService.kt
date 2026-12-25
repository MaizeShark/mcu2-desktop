package dev.teslamcu.phone

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.BatteryManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import org.json.JSONObject

/** What the screen shows: the service's state and the last outcome. */
object Status {
    @Volatile var running = false
    @Volatile var text = "Stopped"
    @Volatile var listener: (() -> Unit)? = null

    fun set(newRunning: Boolean, newText: String) {
        running = newRunning
        text = newText
        Handler(Looper.getMainLooper()).post { listener?.invoke() }
    }
}

/**
 * A foreground service of type "location": it keeps getting GPS fixes with the screen off and the
 * app in the background, and sends each to the bridge. The notification is Android's price for that.
 */
class LocationService : Service(), LocationListener {
    private lateinit var manager: LocationManager
    private var sender: Sender? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var dev = ""
    private var seq = 0
    private var lastNotify = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        val cfg = Config.load(this)
        if (!cfg.valid) {
            Status.set(false, "Not paired")
            stopSelf()
            return START_NOT_STICKY
        }
        if (sender != null) return START_NOT_STICKY      // already running (not sticky: a restart from the background may not start a location service)
        createChannel()
        val notification = notification("Waiting for a fix")
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        dev = Config.deviceId(this)
        sender = Sender(cfg) { outcome ->
            Status.set(true, outcome.text)
            notifyText(outcome.text)
        }.also { it.start() }
        wakeLock = (getSystemService(Context.POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "teslaphone:fixes").apply { acquire() }
        manager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        try {
            requestUpdates()
            Status.set(true, "Waiting for a fix")
        } catch (e: SecurityException) {
            Status.set(false, "No location permission")
            stopSelf()
        }
        return START_NOT_STICKY
    }

    @SuppressLint("MissingPermission")
    private fun requestUpdates() {
        // GPS only, once a second: what a car needs. (FusedLocationProviderClient from Play Services would
        // also work indoors and save power, at the price of that dependency.)
        manager.requestLocationUpdates(LocationManager.GPS_PROVIDER, 1000L, 0f, this, Looper.getMainLooper())
    }

    override fun onLocationChanged(location: Location) {
        val j = JSONObject()
        j.put("v", 1).put("t", location.time).put("lat", location.latitude).put("lon", location.longitude)
        if (location.hasAltitude()) j.put("alt", location.altitude)
        if (location.hasAccuracy()) j.put("acc", location.accuracy.toDouble())
        if (Build.VERSION.SDK_INT >= 26 && location.hasVerticalAccuracy()) j.put("vacc", location.verticalAccuracyMeters.toDouble())
        if (location.hasSpeed()) j.put("speed", location.speed.toDouble())
        if (location.hasBearing()) j.put("bearing", location.bearing.toDouble())
        battery()?.let { (level, charging) -> j.put("bat", level).put("charging", charging) }
        j.put("src", "android").put("dev", dev).put("seq", ++seq)
        sender?.submit(j.toString())
    }

    private fun battery(): Pair<Int, Boolean>? {
        val i = registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)) ?: return null
        val level = i.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        if (level < 0 || scale <= 0) return null
        val status = i.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
        val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
        return (level * 100 / scale) to charging
    }

    // LocationListener's other methods: not default methods before Android 11
    override fun onProviderEnabled(provider: String) {}
    override fun onProviderDisabled(provider: String) {
        Status.set(true, "GPS is switched off")
        notifyText("GPS is switched off")
    }
    @Deprecated("not called since Android 10")
    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {}

    override fun onDestroy() {
        if (::manager.isInitialized) manager.removeUpdates(this)
        sender?.stop()
        sender = null
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        Status.set(false, "Stopped")
        super.onDestroy()
    }

    private fun createChannel() {
        val channel = NotificationChannel(CHANNEL, "Position sending", NotificationManager.IMPORTANCE_LOW)
        (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(channel)
    }

    private fun notification(text: String): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(
            this, 1, Intent(this, LocationService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setContentTitle("Sending the position to the car PC")
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(open)
            .addAction(Notification.Action.Builder(null, "Stop", stop).build())
            .build()
    }

    private fun notifyText(text: String) {
        val now = System.currentTimeMillis()
        if (now - lastNotify < 5000) return      // the notification isn't a display
        lastNotify = now
        (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).notify(NOTIFICATION_ID, notification(text))
    }

    companion object {
        const val CHANNEL = "phone-gps"
        const val NOTIFICATION_ID = 1
        const val ACTION_STOP = "dev.teslamcu.phone.STOP"
    }
}
