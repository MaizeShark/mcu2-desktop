plugins {
    id("com.android.application")
}

android {
    namespace = "dev.teslamcu.phone"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.teslamcu.phone"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // signed with the debug key so `assembleRelease` gives an installable file for your own phone
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

// No dependencies: the platform's LocationManager, HttpsURLConnection and org.json are enough.
