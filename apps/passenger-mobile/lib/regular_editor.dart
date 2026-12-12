import 'package:flutter/material.dart';
import 'package:transit_api/transit_api.dart';

class JourneyEditor extends StatefulWidget {
  final List<Json> stops;
  final Json? existing;
  final bool ml;
  const JourneyEditor({
    super.key,
    required this.stops,
    required this.ml,
    this.existing,
  });
  @override
  State<JourneyEditor> createState() => _Editor();
}

class _Editor extends State<JourneyEditor> {
  late String pickup, destination;
  late int days;
  late bool pickupAlert, dropAlert, confirmation;
  String t(String en, String ml) => widget.ml ? ml : en;
  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    pickup = e?['pickup_id'] ?? widget.stops.first['id'];
    destination = e?['destination_id'] ?? widget.stops.last['id'];
    days = e?['weekdays'] ?? 31;
    pickupAlert = e?['pickup_alert'] ?? true;
    dropAlert = e?['drop_alert'] ?? true;
    confirmation = e?['confirm_required'] ?? true;
  }

  @override
  Widget build(BuildContext context) {
    final later = widget.stops
        .skipWhile((s) => s['id'] != pickup)
        .skip(1)
        .toList();
    Widget menu(
      String title,
      List<Json> stops,
      String current,
      void Function(String) choose,
    ) => DropdownButtonFormField<String>(
      key: ValueKey('$title/$current'),
      initialValue: current,
      isExpanded: true,
      decoration: InputDecoration(labelText: title),
      items: [
        for (final s in stops)
          DropdownMenuItem(
            value: s['id'] as String,
            child: Text(s[widget.ml ? 'name_ml' : 'name']),
          ),
      ],
      onChanged: (s) {
        if (s != null) setState(() => choose(s));
      },
    );
    return AlertDialog(
      title: Text(t('Regular journey', 'പതിവ് യാത്ര')),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            menu(
              t('Pickup', 'കയറുന്ന സ്റ്റോപ്പ്'),
              widget.stops.take(widget.stops.length - 1).toList(),
              pickup,
              (s) {
                pickup = s;
                final next = widget.stops
                    .skipWhile((o) => o['id'] != s)
                    .skip(1);
                if (!next.any((o) => o['id'] == destination)) {
                  destination = next.first['id'];
                }
              },
            ),
            const SizedBox(height: 12),
            menu(
              t('Destination', 'ഇറങ്ങുന്ന സ്റ്റോപ്പ്'),
              later,
              destination,
              (s) => destination = s,
            ),
            Wrap(
              children: [
                for (final (i, label)
                    in (widget.ml
                            ? ['തി', 'ചൊ', 'ബു', 'വ്യാ', 'വെ', 'ശ', 'ഞാ']
                            : ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])
                        .indexed)
                  FilterChip(
                    label: Text(label),
                    selected: days & (1 << i) != 0,
                    onSelected: (_) => setState(() => days ^= 1 << i),
                  ),
              ],
            ),
            CheckboxListTile(
              value: pickupAlert,
              title: Text(t('Pickup alert', 'കയറാനുള്ള അറിയിപ്പ്')),
              onChanged: (v) => setState(() => pickupAlert = v!),
            ),
            CheckboxListTile(
              value: dropAlert,
              title: Text(t('Destination alert', 'ഇറങ്ങാനുള്ള അറിയിപ്പ്')),
              onChanged: (v) => setState(() => dropAlert = v!),
            ),
            CheckboxListTile(
              value: confirmation,
              title: Text(
                t(
                  'Confirm travel before destination alert',
                  'അറിയിപ്പിന് മുമ്പ് യാത്ര സ്ഥിരീകരിക്കുക',
                ),
              ),
              onChanged: (v) => setState(() => confirmation = v!),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(t('Cancel', 'റദ്ദാക്കുക')),
        ),
        FilledButton(
          onPressed: days == 0 || (!pickupAlert && !dropAlert)
              ? null
              : () => Navigator.pop(context, <String, dynamic>{
                  'pickup_id': pickup,
                  'destination_id': destination,
                  'weekdays': days,
                  'pickup_alert': pickupAlert,
                  'drop_alert': dropAlert,
                  'confirm_required': confirmation,
                  'paused': widget.existing?['paused'] ?? false,
                }),
          child: Text(t('Save', 'സേവ് ചെയ്യുക')),
        ),
      ],
    );
  }
}
