import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:passenger/school_home.dart';

void main() {
  testWidgets('siblings sharing one stop each have a named trip', (
    tester,
  ) async {
    String? selected;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Column(
            children: [
              for (final child in ['Devi', 'Ravi'])
                GuardianTripTile(
                  trip: {
                    'student_name': child,
                    'label': 'Bus 7',
                    'stop': 'Bridge',
                  },
                  selected: false,
                  onTap: () => selected = child,
                ),
            ],
          ),
        ),
      ),
    );
    expect(find.text('Bus 7 · Bridge'), findsNWidgets(2));
    expect(find.text('Ravi'), findsOneWidget);
    await tester.tap(find.text('Devi'));
    expect(selected, 'Devi');
  });

  testWidgets('school home requires pairing and hides public discovery', (
    tester,
  ) async {
    await tester.pumpWidget(const MaterialApp(home: SchoolHome()));
    expect(find.text('School bus tracking'), findsOneWidget);
    expect(find.text('Pairing code from your school'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });
}
