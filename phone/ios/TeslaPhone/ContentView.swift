import SwiftUI

struct ContentView: View {
    @StateObject private var location = LocationController()
    @State private var config = Config.load()
    @State private var link = ""
    @State private var testResult = ""
    @State private var keepScreenOn = false

    var body: some View {
        NavigationView {
            Form {
                Section("Pairing link (./tesla phone prints it)") {
                    TextField("teslaphone://pair?host=...", text: $link)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Use the link, or paste from the clipboard") {
                        let text = link.isEmpty ? (UIPasteboard.general.string ?? "") : link
                        if let c = Config.parse(link: text, old: config) { apply(c); link = "" } else { testResult = "No pairing link found" }
                    }
                }
                Section("Bridge") {
                    TextField("Host (this PC's address)", text: $config.host)
                        .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                    TextField("Port", value: $config.port, format: .number.grouping(.never)).keyboardType(.numberPad)
                    SecureField("Token", text: $config.token)
                    TextField("Certificate SHA-256 (empty: system trust)", text: $config.fingerprint)
                        .textInputAutocapitalization(.never).autocorrectionDisabled()
                    Toggle("HTTPS", isOn: $config.tls)
                }
                Section {
                    Button("Test the connection") {
                        testResult = "Testing..."
                        BridgeClient(config: config).test { _, text in DispatchQueue.main.async { testResult = text } }
                    }
                    Toggle("Keep the screen on", isOn: $keepScreenOn)
                    Button(location.running ? "Stop" : "Start") {
                        if location.running {
                            location.stop()
                        } else {
                            config.save()
                            location.start(config, keepScreenOn: keepScreenOn)
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(location.running ? .red : .blue)
                }
                Section("Status") {
                    Text(location.status)
                    if !testResult.isEmpty { Text(testResult).foregroundColor(.secondary) }
                    Text("With the screen locked it goes on: iOS shows a blue indicator while the app uses the location.")
                        .font(.footnote).foregroundColor(.secondary)
                }
            }
            .navigationTitle("Position to the car PC")
        }
        .navigationViewStyle(.stack)
        .onOpenURL { url in
            if let c = Config.parse(link: url.absoluteString, old: config) { apply(c) }
        }
    }

    private func apply(_ c: Config) {
        config = c
        c.save()
        testResult = "Paired with \(c.host)"
    }
}
