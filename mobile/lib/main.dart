import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;
import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

const storage = FlutterSecureStorage();
const firebaseAppId = String.fromEnvironment('FIREBASE_APP_ID');
const firebaseApiKey = String.fromEnvironment('FIREBASE_API_KEY');
const firebaseProject = String.fromEnvironment('FIREBASE_PROJECT_ID');
const firebaseSender = String.fromEnvironment('FIREBASE_SENDER_ID');
final local = FlutterLocalNotificationsPlugin();
bool pushReady = false;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  try {
    await local.initialize(const InitializationSettings(android: AndroidInitializationSettings('@mipmap/ic_launcher')));
    await local.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>()?.createNotificationChannel(
      const AndroidNotificationChannel('sales', 'Merchant sales', importance: Importance.high));
    if (firebaseAppId.isNotEmpty && firebaseApiKey.isNotEmpty && firebaseProject.isNotEmpty && firebaseSender.isNotEmpty) {
      await Firebase.initializeApp(options: const FirebaseOptions(apiKey: firebaseApiKey, appId: firebaseAppId, messagingSenderId: firebaseSender, projectId: firebaseProject));
      pushReady = true;
      FirebaseMessaging.onMessage.listen((message) {
        final n = message.notification;
        if (n != null) {
          local.show((message.data['sale_id'] ?? message.messageId ?? n.title ?? '').hashCode & 0x7fffffff, n.title, n.body,
            const NotificationDetails(android: AndroidNotificationDetails('sales', 'Merchant sales', importance: Importance.high, priority: Priority.high)));
        }
      });
    }
  } catch (e) {
    debugPrint('Notification initialization failed');
  }
  runApp(const ExileApp());
}

class ExileApp extends StatelessWidget {
  const ExileApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'Exile Trade Notify',
    theme: ThemeData(colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xffc7a15c), brightness: Brightness.dark), useMaterial3: true),
    home: const Home(),
  );
}

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  final url = TextEditingController(), token = TextEditingController(), league = TextEditingController(), currency = TextEditingController(), minimum = TextEditingController(text:'0');
  List<dynamic> sales = [];
  Map<String,dynamic> stats = {};
  String status = 'Configure your server';
  bool busy = false;
  int index = 0;
  StreamSubscription<RemoteMessage>? messages, opened;
  StreamSubscription<String>? refreshTokens;
  Timer? timer;
  @override
  void initState() {
    super.initState();
    load();
    if (pushReady) {
      messages = FirebaseMessaging.onMessage.listen((_) => refresh());
      opened = FirebaseMessaging.onMessageOpenedApp.listen((_) => refresh());
      refreshTokens = FirebaseMessaging.instance.onTokenRefresh.listen((t) async {
        if (token.text.isNotEmpty && await storage.read(key:'push') == 'true') {
          try { await register(t); } catch (_) {}
        }
      });
    }
    timer = Timer.periodic(const Duration(minutes:1), (_) { if (url.text.isNotEmpty) refresh(); });
  }
  Future<void> load() async {
    final values = await Future.wait([storage.read(key:'url'),storage.read(key:'token'),storage.read(key:'league'),storage.read(key:'currency'),storage.read(key:'minimum')]);
    if (!mounted) return;
    url.text=values[0]??''; token.text=values[1]??''; league.text=values[2]??''; currency.text=values[3]??''; minimum.text=values[4]??'0';
    if(url.text.isNotEmpty) await refresh();
  }
  Uri endpoint(String path, [Map<String,String>? query]) {
    final base = Uri.parse(url.text.trim());
    if (base.scheme != 'https' || base.host.isEmpty || base.userInfo.isNotEmpty || base.hasQuery || base.hasFragment) {
      throw Exception('Use your HTTPS server URL');
    }
    return base.replace(path: base.path.replaceFirst(RegExp(r'/+$'),'')+path, queryParameters:query);
  }
  Map<String,String> get headers => {'Authorization':'Bearer ${token.text.trim()}','Content-Type':'application/json'};
  Future<dynamic> request(String method,String path,{Map<String,dynamic>? body,Map<String,String>? query}) async {
    final client=http.Client();
    try {
      final req=http.Request(method,endpoint(path,query))..headers.addAll(headers)..followRedirects=false;
      if(body!=null) req.body=jsonEncode(body);
      final response=await http.Response.fromStream(await client.send(req).timeout(const Duration(seconds:15))).timeout(const Duration(seconds:15));
      if(response.statusCode!=200) throw Exception('Server HTTP ${response.statusCode}');
      return jsonDecode(response.body);
    } finally { client.close(); }
  }
  Future<void> refresh() async {
    if(!mounted || busy || url.text.isEmpty) return;
    setState(() {busy=true; status='Synchronizing...';});
    try {
      final q={'league':league.text.trim()};
      final rows=await request('GET','/v1/sales',query:q);
      final totals=await request('GET','/v1/stats',query:q);
      if(mounted) setState(() {sales=rows as List; stats=Map<String,dynamic>.from(totals); status='Connected';});
    } catch(e) {if(mounted) setState(()=>status=e.toString());}
    finally {if(mounted) setState(()=>busy=false);}
  }
  Future<void> register(String fcmToken) async {
    final amount=double.tryParse(minimum.text);
    if(amount==null || !amount.isFinite || amount<0) throw Exception('Invalid minimum');
    await request('POST','/v1/devices',body:{'token':fcmToken,'currency':currency.text.trim(),'minimum':minimum.text});
    await storage.write(key:'registeredToken',value:fcmToken);
  }
  Future<void> save() async {
    try {
      endpoint('/health');
      if(token.text.trim().length<32) throw Exception('Invalid server access token');
      for(final entry in {'url':url.text.trim(),'token':token.text.trim(),'league':league.text.trim(),'currency':currency.text.trim(),'minimum':minimum.text}.entries){
        await storage.write(key:entry.key,value:entry.value);
      }
      if(pushReady && await storage.read(key:'push')=='true') {
        final t=await FirebaseMessaging.instance.getToken();
        if(t!=null) await register(t);
      }
      await refresh();
    } catch(e){if(mounted) setState(()=>status=e.toString());}
  }
  Future<void> importSnapshot() async {
    final controller=TextEditingController();
    final raw=await showDialog<String>(context:context,builder:(ctx)=>AlertDialog(
      title:const Text('Import authorized sale snapshot'),
      content:TextField(controller:controller,maxLines:8,decoration:const InputDecoration(hintText:'Paste snapshot JSON')),
      actions:[TextButton(onPressed:()=>Navigator.pop(ctx),child:const Text('Cancel')),
        FilledButton(onPressed:()=>Navigator.pop(ctx,controller.text),child:const Text('Import'))],
    ));
    controller.dispose();
    if(raw==null || !mounted) return;
    try{
      final body=Map<String,dynamic>.from(jsonDecode(raw) as Map);
      final result=await request('POST','/v1/import',body:body);
      await refresh();
      if(mounted) setState(()=>status='Imported: ${result['added']} new sales; ${result['queued']} notifications');
    }catch(e){if(mounted)setState(()=>status=e.toString());}
  }
  Future<void> enablePush() async {
    try {
      if(!pushReady) throw Exception('This build has no Firebase configuration');
      final permission=await FirebaseMessaging.instance.requestPermission();
      if(permission.authorizationStatus==AuthorizationStatus.denied) throw Exception('Notification permission denied');
      final t=await FirebaseMessaging.instance.getToken();
      if(t==null) throw Exception('No device token');
      await register(t);
      await storage.write(key:'push',value:'true');
      if(mounted) setState(()=>status='Push notifications enabled');
    }catch(e){if(mounted)setState(()=>status=e.toString());}
  }
  Future<void> disablePush() async {
    try{
      final t=await storage.read(key:'registeredToken');
      if(t!=null) await request('DELETE','/v1/devices',body:{'token':t});
      await storage.delete(key:'registeredToken');
      await storage.write(key:'push',value:'false');
      if(mounted)setState(()=>status='Push notifications disabled');
    }catch(e){if(mounted)setState(()=>status=e.toString());}
  }
  @override
  void dispose(){
    messages?.cancel(); opened?.cancel(); refreshTokens?.cancel(); timer?.cancel();
    for(final c in [url,token,league,currency,minimum]){c.dispose();}
    super.dispose();
  }
  String localTime(dynamic value) {
    final d=DateTime.tryParse(value.toString())?.toLocal();
    return d==null?value.toString():d.toString().split('.').first;
  }
  void detail(Map<String,dynamic> s) {
    final item=Map<String,dynamic>.from(s['item'] as Map);
    final mods=[for(final k in ['implicitMods','explicitMods','fracturedMods','craftedMods']) if(item[k] is List) ...List<dynamic>.from(item[k])];
    showModalBottomSheet(context:context,showDragHandle:true,builder:(_)=>ListView(padding:const EdgeInsets.all(24),children:[
      Text(s['name'].toString(),style:Theme.of(context).textTheme.headlineSmall),
      Text('${s['amount']} ${s['currency']}'),Text(localTime(s['sold_at'])),
      Text(item['typeLine']?.toString()??''),Text('Item level: ${item['ilvl']??'-'}'),
      const Divider(),for(final m in mods) Text(m.toString()),
    ]));
  }
  Widget field(TextEditingController c,String label,{bool secret=false}) => Padding(padding:const EdgeInsets.only(bottom:12),child:TextField(controller:c,obscureText:secret,decoration:InputDecoration(labelText:label,border:const OutlineInputBorder())));
  @override
  Widget build(BuildContext context) {
    final totals=stats['totals'] as Map? ?? {};
    return Scaffold(
      appBar:AppBar(title:const Text('EXILE TRADE NOTIFY'),actions:[IconButton(onPressed:busy?null:refresh,icon:const Icon(Icons.refresh))]),
      body:SafeArea(child:Column(children:[
        Padding(padding:const EdgeInsets.all(8),child:Text(status)),
        if(busy) const LinearProgressIndicator(),
        Expanded(child:index==1?ListView(padding:const EdgeInsets.all(16),children:[
          field(url,'HTTPS server URL'),field(token,'Server token',secret:true),field(league,'League (optional)'),field(currency,'Currency filter (e.g. divine)'),field(minimum,'Minimum amount'),
          FilledButton(onPressed:save,child:const Text('Save and connect')),
          FilledButton.tonal(onPressed:enablePush,child:const Text('Enable push notifications')),
          OutlinedButton(onPressed:disablePush,child:const Text('Disable push notifications')),
          Text(pushReady?'Firebase configured':'Firebase not configured in this build'),
          OutlinedButton(onPressed:importSnapshot,child:const Text('Import sale snapshot')),
          const Text('This product is not affiliated with or endorsed by Grinding Gear Games.'),
        ]):RefreshIndicator(onRefresh:refresh,child:ListView(physics:const AlwaysScrollableScrollPhysics(),padding:const EdgeInsets.all(16),children:[
          Text('Merchant sales',style:Theme.of(context).textTheme.headlineMedium),
          Card(child:Padding(padding:const EdgeInsets.all(16),child:Column(crossAxisAlignment:CrossAxisAlignment.start,children:[
            Text('${stats['count']??0} items sold',style:Theme.of(context).textTheme.titleLarge),
            for(final e in totals.entries) Text('${e.value} ${e.key}'),
          ]))),
          if(sales.isEmpty) const Padding(padding:EdgeInsets.all(24),child:Text('No sales yet. Connect a server or import a snapshot.')),
          for(final raw in sales) Card(child:ListTile(leading:const Icon(Icons.diamond_outlined),title:Text(raw['name'].toString()),subtitle:Text('${raw['league']} - ${localTime(raw['sold_at'])}'),trailing:Text('${raw['amount']} ${raw['currency']}'),onTap:()=>detail(Map<String,dynamic>.from(raw)))),
        ]))),
      ])),
      bottomNavigationBar:NavigationBar(selectedIndex:index,onDestinationSelected:(i)=>setState(()=>index=i),destinations:const [NavigationDestination(icon:Icon(Icons.receipt_long),label:'Sales'),NavigationDestination(icon:Icon(Icons.settings),label:'Settings')]),
    );
  }
}
