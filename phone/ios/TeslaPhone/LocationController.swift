import CoreLocation
import UIKit

/// CoreLocation with the "location" background mode: with the blue status bar (or pill) indicator the
/// app keeps getting fixes with the screen locked and sends each to the bridge.
final class LocationController: NSObject, ObservableObject, CLLocationManagerDelegate {
    @Published var running = false
    @Published var status = "Stopped"

    private let manager = CLLocationManager()
    private var sender: FixSender?
    private var seq = 0
    private var keepScreenOn = false

    override init() {
        super.init()
        manager.delegate = self
        UIDevice.current.isBatteryMonitoringEnabled = true
    }

    func start(_ config: Config, keepScreenOn: Bool) {
        guard config.isValid else { status = "Not paired"; return }
        self.keepScreenOn = keepScreenOn
        let s = FixSender(config: config)
        s.report = { [weak self] ok, text in DispatchQueue.main.async { self?.status = text } }
        sender = s
        running = true
        status = "Waiting for a fix"
        switch manager.authorizationStatus {
        case .notDetermined:
            manager.requestWhenInUseAuthorization()      // continues in locationManagerDidChangeAuthorization
        case .authorizedWhenInUse, .authorizedAlways:
            beginUpdates()
        default:
            status = "No location permission: Settings > Privacy > Location Services"
            running = false
        }
    }

    func stop() {
        manager.stopUpdatingLocation()
        manager.allowsBackgroundLocationUpdates = false
        UIApplication.shared.isIdleTimerDisabled = false
        sender = nil
        running = false
        status = "Stopped"
    }

    private func beginUpdates() {
        manager.desiredAccuracy = kCLLocationAccuracyBestForNavigation
        manager.activityType = .automotiveNavigation
        manager.distanceFilter = kCLDistanceFilterNone
        manager.pausesLocationUpdatesAutomatically = false
        manager.allowsBackgroundLocationUpdates = true
        manager.showsBackgroundLocationIndicator = true
        manager.startUpdatingLocation()
        UIApplication.shared.isIdleTimerDisabled = keepScreenOn
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        guard running else { return }
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways:
            beginUpdates()
        case .denied, .restricted:
            stop()
            status = "No location permission: Settings > Privacy > Location Services"
        default:
            break
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        for loc in locations where loc.horizontalAccuracy >= 0 {        // negative = no valid position
            seq += 1
            var j: [String: Any] = [
                "v": 1, "t": Int64(loc.timestamp.timeIntervalSince1970 * 1000),
                "lat": loc.coordinate.latitude, "lon": loc.coordinate.longitude,
                "acc": loc.horizontalAccuracy, "src": "ios", "dev": Config.deviceId, "seq": seq,
            ]
            if loc.verticalAccuracy >= 0 { j["alt"] = loc.altitude; j["vacc"] = loc.verticalAccuracy }
            if loc.speed >= 0 { j["speed"] = loc.speed }
            if loc.course >= 0 { j["bearing"] = loc.course }
            let level = UIDevice.current.batteryLevel
            if level >= 0 {
                j["bat"] = Int((level * 100).rounded())
                j["charging"] = UIDevice.current.batteryState == .charging || UIDevice.current.batteryState == .full
            }
            if let body = try? JSONSerialization.data(withJSONObject: j) { sender?.submit(body) }
        }
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        // kCLErrorLocationUnknown: no fix yet, CoreLocation keeps trying
        if (error as? CLError)?.code != .locationUnknown { status = error.localizedDescription }
    }
}
