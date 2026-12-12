import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

String? referenceFrom(Uri? uri) {
  if (uri == null ||
      !['http', 'https'].contains(uri.scheme) ||
      uri.pathSegments.length != 2 ||
      uri.pathSegments.first != 'b') {
    return null;
  }
  final ref = uri.pathSegments.last;
  return RegExp(r'^[A-Za-z0-9_-]{1,100}$').hasMatch(ref) ? ref : null;
}

class ScanBus extends StatefulWidget {
  const ScanBus({super.key});
  @override
  State<ScanBus> createState() => _ScanBus();
}

class _ScanBus extends State<ScanBus> {
  bool finished = false;
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Scan bus QR')),
    body: MobileScanner(
      onDetect: (capture) {
        for (final code in capture.barcodes) {
          final ref = referenceFrom(Uri.tryParse(code.rawValue ?? ''));
          if (!finished && ref != null) {
            finished = true;
            Navigator.pop(context, ref);
            return;
          }
        }
      },
    ),
  );
}
