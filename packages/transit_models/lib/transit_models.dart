class TransitException implements Exception {
  final int status;
  final String message;
  TransitException(this.status, this.message);
  @override
  String toString() => message;
}

typedef Json = Map<String, dynamic>;
