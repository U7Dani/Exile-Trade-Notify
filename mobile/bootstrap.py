"""Generate Flutter platform scaffolding without replacing application sources."""
import pathlib, subprocess, shutil
root = pathlib.Path(__file__).resolve().parent
tmp = root / ".platform_temp"
if tmp.exists():
    shutil.rmtree(tmp)
subprocess.run(["flutter","create","--platforms=android,ios","--org","com.exiletrade","--project-name","exile_trade_notify",str(tmp)],check=True,shell=False)
for platform in ("android","ios"):
    dest=root/platform
    if not dest.exists():
        shutil.copytree(tmp/platform,dest)
manifest=root/"android/app/src/main/AndroidManifest.xml"
s=manifest.read_text()
if "android.permission.INTERNET" not in s:
    s=s.replace("<application",'<uses-permission android:name="android.permission.INTERNET" />\n    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />\n    <application',1)
if "com.google.firebase.messaging.default_notification_channel_id" not in s:
    s=s.replace("</application>",'<meta-data android:name="com.google.firebase.messaging.default_notification_channel_id" android:value="sales" />\n    </application>')
manifest.write_text(s)
gradle=root/"android/app/build.gradle.kts"
if gradle.exists():
    s=gradle.read_text()
    if "isCoreLibraryDesugaringEnabled" not in s:
        s=s.replace("compileOptions {","compileOptions {\n        isCoreLibraryDesugaringEnabled = true")
        s+='\ndependencies { coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4") }\n'
    s=s.replace("minSdk = flutter.minSdkVersion","minSdk = maxOf(flutter.minSdkVersion, 23)")
    gradle.write_text(s)
shutil.rmtree(tmp)
