import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:sqflite/sqflite.dart';
import 'package:transit_api/transit_api.dart';

bool isNetworkError(Object e) =>
    e is SocketException || e is TimeoutException || e is HttpException;

class JourneyCache {
  final Database db;
  JourneyCache(this.db);

  static Future<void> upgrade(Database db) async {
    await db.execute(
      'CREATE TABLE responses(path TEXT PRIMARY KEY, data TEXT NOT NULL)',
    );
    await db.execute(
      'CREATE TABLE pending_edits(id TEXT PRIMARY KEY, path TEXT NOT NULL, method TEXT NOT NULL, body TEXT NOT NULL, label TEXT NOT NULL)',
    );
  }

  Future<dynamic> fetch(
    String path,
    TransitApi api,
    void Function() onOffline,
  ) async {
    try {
      final value = await api.request(path);
      await db.insert('responses', {
        'path': path,
        'data': jsonEncode(value),
      }, conflictAlgorithm: ConflictAlgorithm.replace);
      return value;
    } catch (e) {
      if (!isNetworkError(e)) rethrow;
      onOffline();
      final result = await db.query(
        'responses',
        where: 'path=?',
        whereArgs: [path],
      );
      if (result.isEmpty) rethrow;
      return jsonDecode(result.single['data'] as String);
    }
  }

  Future<void> save(
    String id,
    String path,
    String method,
    Json body,
    String label,
  ) async {
    await db.insert('pending_edits', {
      'id': id,
      'path': path,
      'method': method,
      'body': jsonEncode(body),
      'label': label,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<List<Map<String, Object?>>> pending() =>
      db.query('pending_edits', orderBy: 'rowid');
  Future<int> discard(String id) =>
      db.delete('pending_edits', where: 'id=?', whereArgs: [id]);
}
