import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';

/// Result of `GET /api/v1/health/ready`.
sealed class ApiReadiness {
  const ApiReadiness();
}

class ApiReady extends ApiReadiness {
  const ApiReady();
}

class ApiNotReady extends ApiReadiness {
  const ApiNotReady(this.reason);

  /// Short human-readable explanation shown on the home screen.
  final String reason;
}

/// Calls the readiness probe. Never throws: every failure becomes
/// [ApiNotReady] with a reason, so the UI never shows a false "ready".
Future<ApiReadiness> checkReadiness(Dio dio) async {
  try {
    final response = await dio.get<Object?>('/health/ready');
    final body = response.data;
    if (response.statusCode == 200 && body is Map && body['status'] == 'ok') {
      return const ApiReady();
    }
    return ApiNotReady('Unexpected response (HTTP ${response.statusCode})');
  } on DioException catch (e) {
    final status = e.response?.statusCode;
    if (status != null) {
      final data = e.response?.data;
      final error = data is Map ? data['error'] : null;
      final code = error is Map ? error['code'] : null;
      return ApiNotReady(
        code is String ? 'HTTP $status: $code' : 'HTTP $status',
      );
    }
    return switch (e.type) {
      DioExceptionType.connectionTimeout ||
      DioExceptionType.receiveTimeout ||
      DioExceptionType.sendTimeout => const ApiNotReady('Timed out'),
      _ => const ApiNotReady('Cannot connect to the API'),
    };
  }
}

final apiReadinessProvider = FutureProvider<ApiReadiness>(
  (ref) => checkReadiness(ref.watch(dioProvider)),
);
