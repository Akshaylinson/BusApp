import 'package:flutter/material.dart';

ThemeData transitTheme() => ThemeData(
  colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xff16564d)),
  scaffoldBackgroundColor: const Color(0xfff5f6f2),
  useMaterial3: true,
  inputDecorationTheme: const InputDecorationTheme(
    border: OutlineInputBorder(),
  ),
);

class LanguageButton extends StatelessWidget {
  final bool malayalam;
  final VoidCallback toggle;
  const LanguageButton(this.malayalam, this.toggle, {super.key});
  @override
  Widget build(BuildContext context) => TextButton(
    onPressed: toggle,
    child: Text(malayalam ? 'English' : 'മലയാളം'),
  );
}
