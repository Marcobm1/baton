plugins {
    id("com.android.application")
}

// The number of the workflow's run, which only its release job gives. Without it this is a copy
// built by hand: it never looks for updates (docs/apps.md, "off").
val run = providers.environmentVariable("HUO_RUN").orNull?.toIntOrNull()
val keystore = providers.environmentVariable("ANDROID_KEYSTORE_FILE").orNull

android {
    namespace = "io.github.marcobm1.huo"
    compileSdk = 37
    buildToolsVersion = "37.0.0"

    defaultConfig {
        applicationId = "io.github.marcobm1.huo"
        minSdk = 29
        targetSdk = 37
        versionCode = run ?: 1
        versionName = "0.1.${run ?: 0}"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (keystore != null) create("release") {
            storeFile = file(keystore)
            storeType = "PKCS12"
            storePassword = providers.environmentVariable("ANDROID_KEYSTORE_PASSWORD").get()
            keyAlias = "huo"
            keyPassword = storePassword
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"          // beside the real one, with its own data
            versionNameSuffix = "-debug"
            buildConfigField("boolean", "UPDATES", "false")
        }
        release {
            // Not shrunk: what is released is the code that the emulator tested.
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("release")
            buildConfigField("boolean", "UPDATES", (run != null).toString())
        }
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        warningsAsErrors = true
        abortOnError = true
        checkDependencies = false
        // Newer versions are looked at by hand: a release of someone else must not turn this red.
        disable += setOf("GradleDependency", "AndroidGradlePluginVersion", "NewerVersionAvailable", "OldTargetApi")
    }

    testOptions {
        unitTests.isReturnDefaultValues = false
    }
}

dependencies {
    implementation("androidx.core:core:1.20.0")
    implementation("androidx.activity:activity:1.13.1")
    implementation("androidx.webkit:webkit:1.18.0")
    implementation("androidx.work:work-runtime:2.12.0")

    testImplementation("junit:junit:4.13.2")
    // Android's own org.json is an empty shell in a test that runs on the computer.
    testImplementation("org.json:json:20260814")

    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test:core:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.4.1")
}
