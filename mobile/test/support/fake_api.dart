import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';

/// What a fake endpoint answers.
class FakeReply {
  const FakeReply(this.status, [this.body]);

  /// `{"error": {...}}` in the API's shape.
  factory FakeReply.error(
    int status,
    String code, {
    Map<String, Object?> details = const {},
  }) => FakeReply(status, {
    'error': {
      'code': code,
      'message': code,
      'details': details,
      'request_id': 'req-test',
    },
  });

  final int status;
  final Object? body;
}

/// One request the app sent.
class Call {
  Call(this.method, this.path, this.query, this.headers, this.data, this.uri);

  final String method;
  final String path;
  final Map<String, dynamic> query;
  final Map<String, String> headers;
  final Object? data;

  /// Full URL, including the configured API base address.
  final Uri uri;

  String? header(String name) => headers[name.toLowerCase()];

  Map<String, Object?> get json => (data as Map).cast<String, Object?>();

  /// Text fields of a multipart body.
  Map<String, String> get formFields =>
      Map.fromEntries((data as FormData).fields);

  @override
  String toString() => '$method $path';
}

typedef Handler = FakeReply Function(Call call);

/// A fake backend: routes `"METHOD /path"` (path without `/api/v1`) to
/// handlers and records every call. Nothing touches the real network.
class FakeApi implements HttpClientAdapter {
  final Map<String, Handler> routes = {};
  final List<Call> calls = [];
  bool offline = false;

  void on(String route, Handler handler) => routes[route] = handler;

  void reply(String route, int status, [Object? body]) =>
      routes[route] = (_) => FakeReply(status, body);

  Iterable<Call> callsTo(String route) =>
      calls.where((c) => '${c.method} ${c.path}' == route);

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    var path = options.uri.path;
    if (path.startsWith('/api/v1')) path = path.substring('/api/v1'.length);
    final headers = {
      for (final e in options.headers.entries)
        e.key.toLowerCase(): '${e.value}',
    };
    final call = Call(
      options.method,
      path,
      options.uri.queryParametersAll,
      headers,
      options.data,
      options.uri,
    );
    calls.add(call);
    if (offline) {
      throw DioException.connectionError(
        requestOptions: options,
        reason: 'offline',
      );
    }
    final handler = routes['${options.method} $path'];
    final reply = handler == null
        ? FakeReply.error(404, 'NOT_FOUND')
        : handler(call);
    final body = reply.body;
    if (body is Uint8List) {
      return ResponseBody.fromBytes(body, reply.status);
    }
    return ResponseBody.fromString(
      body == null ? '' : jsonEncode(body),
      reply.status,
      headers: {
        Headers.contentTypeHeader: [Headers.jsonContentType],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}
