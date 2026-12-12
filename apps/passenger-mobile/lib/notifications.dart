import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:transit_api/transit_api.dart';

const livePush = bool.fromEnvironment('LIVE_PUSH');
Future<void> firebase() async {
  if (Firebase.apps.isNotEmpty) return;
  const key = String.fromEnvironment('FIREBASE_API_KEY'),
      project = String.fromEnvironment('FIREBASE_PROJECT_ID'),
      sender = String.fromEnvironment('FIREBASE_SENDER_ID');
  final appId = Platform.isIOS
      ? const String.fromEnvironment('FIREBASE_IOS_APP_ID')
      : const String.fromEnvironment('FIREBASE_ANDROID_APP_ID');
  if ([key, project, sender, appId].contains('')) {
    throw StateError('Live push requires Firebase app configuration.');
  }
  await Firebase.initializeApp(
    options: FirebaseOptions(
      apiKey: key,
      appId: appId,
      messagingSenderId: sender,
      projectId: project,
    ),
  );
}

@pragma('vm:entry-point')
Future<void> backgroundPush(RemoteMessage message) async {
  await firebase();
}

class PassengerPush {
  final local = FlutterLocalNotificationsPlugin();
  final subscriptions = <StreamSubscription<dynamic>>[];
  final seen = <String>{};
  bool initialized = false;
  Future<void> start(
    void Function(Json) open,
    Future<void> Function(String) refresh,
  ) async {
    if (!livePush || initialized) return;
    await firebase();
    FirebaseMessaging.onBackgroundMessage(backgroundPush);
    await local.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('@mipmap/ic_launcher'),
        iOS: DarwinInitializationSettings(
          requestAlertPermission: false,
          requestBadgePermission: false,
          requestSoundPermission: false,
        ),
      ),
      onDidReceiveNotificationResponse: (r) {
        if (r.payload != null) open(jsonDecode(r.payload!));
      },
    );
    final android = local
        .resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin
        >();
    await android?.createNotificationChannel(
      const AndroidNotificationChannel(
        'bus_arrival_alerts',
        'Bus arrival alerts',
        importance: Importance.high,
      ),
    );
    await FirebaseMessaging.instance
        .setForegroundNotificationPresentationOptions(
          alert: false,
          badge: false,
          sound: false,
        );
    subscriptions.add(
      FirebaseMessaging.onMessage.listen((msg) async {
        final data = msg.data, id = data['event_id']?.toString();
        final expiry = DateTime.tryParse(data['expires_at'] ?? '');
        if (id == null ||
            expiry == null ||
            expiry.isBefore(DateTime.now()) ||
            !seen.add('$id${data['alert_type']}')) {
          return;
        }
        if (seen.length > 500) seen.remove(seen.first);
        await local.show(
          id: id.hashCode & 0x7fffffff,
          title: msg.notification?.title,
          body: msg.notification?.body,
          notificationDetails: const NotificationDetails(
            android: AndroidNotificationDetails(
              'bus_arrival_alerts',
              'Bus arrival alerts',
              importance: Importance.high,
              priority: Priority.high,
            ),
            iOS: DarwinNotificationDetails(
              presentAlert: true,
              presentSound: true,
            ),
          ),
          payload: jsonEncode(data),
        );
      }),
    );
    subscriptions.add(
      FirebaseMessaging.onMessageOpenedApp.listen((msg) => open(msg.data)),
    );
    subscriptions.add(
      // The HTTP v1 adapter targets FCM registration tokens.
      // ignore: deprecated_member_use
      FirebaseMessaging.instance.onTokenRefresh.listen((value) {
        refresh(value).catchError((Object _) {
          /* Next foreground registration retries. */
        });
      }),
    );
    initialized = true;
    final initial = await FirebaseMessaging.instance.getInitialMessage();
    if (initial != null) open(initial.data);
    final launch = await local.getNotificationAppLaunchDetails();
    if (launch?.didNotificationLaunchApp == true &&
        launch?.notificationResponse?.payload != null) {
      open(jsonDecode(launch!.notificationResponse!.payload!));
    }
  }

  Future<String?> token() async {
    await firebase();
    final auth = await FirebaseMessaging.instance.requestPermission();
    if (auth.authorizationStatus == AuthorizationStatus.denied) return null;
    // ignore: deprecated_member_use
    return FirebaseMessaging.instance.getToken();
  }

  void dispose() {
    for (final sub in subscriptions) {
      sub.cancel();
    }
  }
}
