# iOS app

Swift 5.9 / SwiftUI, iOS 16 or newer, no packages. `CLLocationManager` with the `location`
background mode (`allowsBackgroundLocationUpdates`, best accuracy for navigation) sends each fix to
`phone-bridge.py` with `URLSession`; the bridge's self-signed certificate is checked by its SHA-256
fingerprint from the pairing link (`BridgeClient.swift`). Settings screen: pairing link, host, port,
token, fingerprint, HTTPS; "Test the connection", Start/Stop, "Keep the screen on".

**Status: never compiled, never run.** It was written without Xcode or a Mac, from the APIs'
documentation. Expect to fix a compile error or two. The logic mirrors the Android app, whose
transport code did run against the real bridge.

## Build (you need a Mac with Xcode 15 or newer, and an iPhone)

```sh
brew install xcodegen
cd phone/ios
xcodegen generate                  # TeslaPhone.xcodeproj from project.yml (not committed)
open TeslaPhone.xcodeproj
```

Without XcodeGen: Xcode > File > New > Project > iOS > App (SwiftUI, Swift), name `TeslaPhone`;
delete the generated Swift files and `ContentView`; drag `TeslaPhone/*.swift` in; replace the
target's Info.plist with `TeslaPhone/Info.plist` (Build Settings > Info.plist File).

Then: select your team (Signing & Capabilities; an Apple ID without the developer program works
for your own phone, the app expires after 7 days), plug in the iPhone, Run. The simulator can
test the screens but its location is fake and background mode doesn't apply. On the phone: Settings >
General > VPN & Device Management > trust your developer certificate, then allow the Local Network
and Location questions.

## Use

Like Android: copy the `teslaphone://pair?...` line from `./tesla phone` to the iPhone (Notes,
Messages), tap it (it opens this app), or paste it into "Pairing link". "Test the connection",
Start, allow the location ("While Using the App" is enough: the background mode keeps it going; the
blue indicator shows), lock the screen.

The token is kept in the app's UserDefaults (its sandbox), not the Keychain: it only lets
someone who has it move the car on your screen. The Info.plist allows plain HTTP to local addresses
(`NSAllowsLocalNetworking`) for the "HTTPS" off setting.
