# Bouncy Castle is reached through its lightweight API only; keep what reflection-free R8 can't see.
-dontwarn org.bouncycastle.**
# The JNI entry point of :argon2.
-keepclasseswithmembernames class * { native <methods>; }
