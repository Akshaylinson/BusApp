import 'package:driver/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('driver starts at staff sign-in', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: DriverHome()));
    expect(find.text('Driver sign-in'), findsOneWidget);
    expect(find.byType(TextField), findsNWidgets(2));
  });
}
