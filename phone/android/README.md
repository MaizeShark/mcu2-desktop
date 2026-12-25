# Android app

Kotlin, no dependencies besides the platform: `LocationManager` (GPS, once a second) in a
foreground service of type `location`, so it goes on with the screen off and the app in the
background (Android shows a notification with a Stop button for that). `HttpsURLConnection` sends
each fix to `phone-bridge.py` and checks the bridge's self-signed certificate by its SHA-256
fingerprint from the pairing link. Settings screen: host, port, token, fingerprint, HTTPS on/off;
"Test the connection", Start/Stop. A `teslaphone://pair?...` link (from `./tesla phone`) or the web
page's link fills the fields: paste it, or open it on the phone.

**Status: compiles (`assembleDebug`, `assembleRelease`); the transport code ran on a JVM against
the real bridge. On a Pixel 7a (Android 17, USB cable, `adb reverse`, HTTP) the pairing link, "Test the
connection", Start/Stop and the foreground service ran, and mock GPS fixes were sent and turned into
"the car shows 20 mph" by the bridge (2026-12-13). Not yet tried: HTTPS with the certificate pin on a
phone, a real GPS fix, the screen off for a long time, a long drive. Treat it as a first draft.**

## Build

You need a JDK 17 or newer, the Android SDK (platform 35, build-tools) and Gradle 9.x (the
project uses Android Gradle Plugin 9.5.1, which compiles Kotlin itself). No Gradle wrapper is
committed (it contains a binary):

```sh
cd phone/android
export ANDROID_HOME=$HOME/Android/Sdk          # or a local.properties with sdk.dir=...
gradle wrapper --gradle-version 9.9.1          # once, if you want ./gradlew; or use "gradle" directly
gradle assembleDebug                           # app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Or open `phone/android` in Android Studio (a recent version that has AGP 9) and run it. Without a
cable: copy the APK to the phone and open it (allow installing from that source).

## Use

1. `./tesla start --phone` (or `./tesla phone`); copy the `teslaphone://pair?...` line to the
   phone (any messenger or notes app), open it there, or paste it into "Pairing link" and
   press the button. Host, port, token and fingerprint are filled in.
2. "Test the connection": it says `connected to the bridge (Model 3)`.
3. Start. Allow the precise location and the notification. Leave the app.

Android may stop background apps on some makers' phones: set the app to "Unrestricted" in the
battery settings. Cleartext HTTP is allowed in the manifest only for the settings' "HTTPS" off
(a cable via `adb reverse`, host `localhost`, or a network you trust).

## Possible next steps

`FusedLocationProviderClient` (Play Services) for indoors and less power; scanning the QR code
in the app (CameraX + ML Kit); a launcher icon; more sensor values in the fix (the protocol
ignores fields it doesn't know).
