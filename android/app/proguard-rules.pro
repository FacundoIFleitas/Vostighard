# The libraries bring their own rules (kotlinx.serialization, Media3, OkHttp, Coil).
# ML Kit (the QR scanner) builds its components by reflection.
-keepclassmembers class * implements com.google.firebase.components.ComponentRegistrar { public <init>(); }
