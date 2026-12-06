"""Generate Flutter platform scaffolding without replacing application sources."""
import pathlib, subprocess, shutil, os
from xml.sax.saxutils import escape
root = pathlib.Path(__file__).resolve().parent
tmp = root / ".platform_temp"
if tmp.exists():
    shutil.rmtree(tmp)
flutter = shutil.which('flutter') or 'flutter'
subprocess.run([flutter,"create","--platforms=android,ios","--org","com.exiletrade","--project-name","exile_trade_notify",str(tmp)],check=True,shell=os.name=='nt')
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
values = {
    'google_app_id': os.getenv('FIREBASE_APP_ID', ''),
    'google_api_key': os.getenv('FIREBASE_API_KEY', ''),
    'project_id': os.getenv('FIREBASE_PROJECT_ID', ''),
    'gcm_defaultSenderId': os.getenv('FIREBASE_SENDER_ID', ''),
}
if all(values.values()):
    target = root/'android/app/src/main/res/values/firebase_config.xml'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('<resources>' + ''.join(f'<string name="{k}" translatable="false">{escape(v)}</string>' for k,v in values.items()) + '</resources>')
shutil.rmtree(tmp)
