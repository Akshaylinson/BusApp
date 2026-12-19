import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:passenger/school_home.dart';

void main() {
  testWidgets('school home requires pairing and hides public discovery', (
    tester,
  ) async {
    await tester.pumpWidget(const MaterialApp(home: SchoolHome()));
    expect(find.text('School bus tracking'), findsOneWidget);
    expect(find.text('Pairing code from your school'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });
}
