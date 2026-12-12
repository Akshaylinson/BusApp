import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:passenger/main.dart';

void main() {
  testWidgets('search opens without sign-in or location permission', (
    tester,
  ) async {
    await tester.pumpWidget(const MaterialApp(home: PassengerHome()));
    expect(find.text('Pickup'), findsOneWidget);
    expect(find.text('My journeys'), findsOneWidget);
  });
}
