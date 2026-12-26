# Add project specific ProGuard rules here.
# You can control the set of applied configuration files using the
# proguardFiles setting in build.gradle.
#
# For more details, see
#   http://developer.android.com/guide/developing/tools/proguard.html

# If your project uses WebView with JS, uncomment the following
# and specify the fully qualified class name to the JavaScript interface
# class:
#-keepclassmembers class fqcn.of.javascript.interface.for.webview {
#   public *;
#}

# Uncomment this to preserve the line number information for
# debugging stack traces.
#-keepattributes SourceFile,LineNumberTable

# If you keep the line number information, uncomment this to
# hide the original source file name.
#-renamesourcefileattribute SourceFile

# cpp/starter.c exports the native method under this name.
-keepclasseswithmembers,includedescriptorclasses class de.kbproductions.gelumpe.EmulatorService {
    native <methods>;
}

# src-tauri/src/sound/android.rs exports its functions under this name.
-keepclasseswithmembers,includedescriptorclasses class de.kbproductions.gelumpe.UsbSound {
    native <methods>;
}
