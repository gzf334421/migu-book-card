import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

val localProps = Properties().apply {
    val file = rootProject.file("local.properties")
    if (file.exists()) file.inputStream().use { load(it) }
}

fun localValue(key: String, fallback: String): String =
    localProps.getProperty(key) ?: System.getenv(key) ?: fallback

val releaseKeystore = file("migubook-release.jks")
val hasReleaseKeystore = releaseKeystore.exists()

android {
    namespace = "com.gzf.migubook"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.gzf.migubook"
        minSdk = 26
        targetSdk = 34
        versionCode = 5
        versionName = "1.0.4"
        resourceConfigurations += listOf("zh")
    }

    signingConfigs {
        if (hasReleaseKeystore) {
            create("release") {
                storeFile = releaseKeystore
                storePassword = localValue("MIGUBOOK_STORE_PASSWORD", "")
                keyAlias = localValue("MIGUBOOK_KEY_ALIAS", "migubook")
                keyPassword = localValue("MIGUBOOK_KEY_PASSWORD", "")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            if (hasReleaseKeystore) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            if (hasReleaseKeystore) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        buildConfig = true
    }

    packaging {
        resources.excludes += setOf("META-INF/*.kotlin_module", "DebugProbesKt.bin")
    }
}

dependencies {
    implementation("org.jetbrains.kotlin:kotlin-stdlib:1.9.24")
}