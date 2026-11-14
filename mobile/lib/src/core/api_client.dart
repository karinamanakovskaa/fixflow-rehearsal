import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../auth/auth_controller.dart';
import '../auth/auth_models.dart';
import '../settings/api_settings.dart';
import 'api_error.dart';
import 'json.dart';

/// Tests replace the network with a fake adapter here; null = real HTTP.
final httpAdapterProvider = Provider<HttpClientAdapter?>((ref) => null);

/// Marks a request whose 401 must NOT end the session (login, restore).
const _ownAuthHandling = 'own_auth_handling';

/// HTTP client bound to the current API base URL. A 401 on a call that
/// carried the session token signs the user out with a clear notice.
final dioProvider = Provider<Dio>((ref) {
  final baseUrl = ref.watch(apiBaseUrlProvider);
  final dio = Dio(
    BaseOptions(
      baseUrl: '$baseUrl/api/v1',
      connectTimeout: const Duration(seconds: 8),
      receiveTimeout: const Duration(seconds: 20),
      sendTimeout: const Duration(seconds: 60),
    ),
  );
  final adapter = ref.watch(httpAdapterProvider);
  if (adapter != null) dio.httpClientAdapter = adapter;
  dio.interceptors.add(
    InterceptorsWrapper(
      onError: (error, handler) {
        final options = error.requestOptions;
        final sentToken = options.headers.containsKey('Authorization');
        if (error.response?.statusCode == 401 &&
            sentToken &&
            options.extra[_ownAuthHandling] != true) {
          final failure = ApiFailure.from(error);
          ref.read(authControllerProvider.notifier).sessionEnded(failure.code);
        }
        handler.next(error);
      },
    ),
  );
  ref.onDispose(dio.close);
  return dio;
});

/// Options for auth calls that handle 401 themselves.
Options ownAuthOptions({String? token}) => Options(
  headers: token == null ? null : {'Authorization': 'Bearer $token'},
  extra: {_ownAuthHandling: true},
);

/// The signed-in user in the selected organization.
class ApiSession {
  const ApiSession({required this.token, required this.me, required this.org});

  final String token;
  final Me me;
  final Membership org;
}

final apiSessionProvider = Provider<ApiSession?>((ref) {
  final auth = ref.watch(authControllerProvider);
  if (auth is SignedIn && auth.org != null) {
    return ApiSession(token: auth.token, me: auth.me, org: auth.org!);
  }
  return null;
});

/// Calls org-scoped endpoints: adds `Authorization: Bearer` and `X-Org-Id`
/// and turns every error into [ApiFailure].
class OrgApi {
  OrgApi(this._dio, this.session);

  final Dio _dio;
  final ApiSession session;

  Options _options() => Options(
    headers: {
      'Authorization': 'Bearer ${session.token}',
      'X-Org-Id': session.org.organizationId,
    },
  );

  Future<T> _wrap<T>(Future<T> Function() call) async {
    try {
      return await call();
    } on DioException catch (e) {
      throw ApiFailure.from(e);
    } on FormatException catch (e) {
      throw ApiFailure(
        kind: FailureKind.unexpected,
        serverMessage: 'Unexpected answer from the server (${e.message})',
      );
    }
  }

  Future<Json> getJson(String path, {Map<String, Object?>? query}) =>
      _wrap(() async {
        final r = await _dio.get<Object?>(
          path,
          queryParameters: query,
          options: _options(),
        );
        return asJson(r.data);
      });

  Future<Json> postJson(String path, {Object? body}) => _wrap(() async {
    final r = await _dio.post<Object?>(path, data: body, options: _options());
    return asJson(r.data);
  });

  Future<Json> postForm(String path, FormData form) => _wrap(() async {
    final r = await _dio.post<Object?>(path, data: form, options: _options());
    return asJson(r.data);
  });

  /// `content_url` from the API is `/api/v1/files/...`; dio already has the
  /// `/api/v1` prefix in its base URL.
  Future<Uint8List> getBytes(String apiPath) => _wrap(() async {
    final path = apiPath.startsWith('/api/v1/')
        ? apiPath.substring('/api/v1'.length)
        : apiPath;
    final r = await _dio.get<List<int>>(
      path,
      options: _options().copyWith(responseType: ResponseType.bytes),
    );
    return Uint8List.fromList(r.data ?? const []);
  });
}

final orgApiProvider = Provider<OrgApi>((ref) {
  final session = ref.watch(apiSessionProvider);
  if (session == null) {
    throw const ApiFailure(kind: FailureKind.unauthorized);
  }
  return OrgApi(ref.watch(dioProvider), session);
});
