import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:exile_trade_notify/main.dart';

void main() {
  testWidgets('Home opens and shows merchant sales', (tester) async {
    const channel=MethodChannel('plugins.it_nomads.com/flutter_secure_storage');
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(channel, (_) async => null);
    await tester.pumpWidget(const ExileApp());
    await tester.pump();
    expect(find.text('Merchant sales'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });
}

