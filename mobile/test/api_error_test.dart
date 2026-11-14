import 'package:dio/dio.dart';
import 'package:fixflow_technician/src/core/api_error.dart';
import 'package:fixflow_technician/src/core/time_format.dart';
import 'package:flutter_test/flutter_test.dart';

DioException badResponse(int status, Object? body) {
  final options = RequestOptions(path: '/x');
  return DioException.badResponse(
    statusCode: status,
    requestOptions: options,
    response: Response(requestOptions: options, statusCode: status, data: body),
  );
}

Map<String, Object?> err(
  String code, [
  Map<String, Object?> details = const {},
]) => {
  'error': {
    'code': code,
    'message': 'server text',
    'details': details,
    'request_id': 'rid-1',
  },
};

void main() {
  test('status codes map to failure kinds', () {
    expect(
      ApiFailure.from(badResponse(401, err('SESSION_EXPIRED'))).kind,
      FailureKind.unauthorized,
    );
    expect(
      ApiFailure.from(badResponse(403, err('FORBIDDEN_ROLE'))).kind,
      FailureKind.forbidden,
    );
    expect(
      ApiFailure.from(badResponse(404, err('REQUEST_NOT_FOUND'))).kind,
      FailureKind.notFound,
    );
    expect(
      ApiFailure.from(badResponse(409, err('STATUS_CHANGED'))).kind,
      FailureKind.conflict,
    );
    expect(
      ApiFailure.from(badResponse(422, err('VALIDATION_ERROR'))).kind,
      FailureKind.validation,
    );
    expect(
      ApiFailure.from(badResponse(502, 'not json')).kind,
      FailureKind.server,
    );
  });

  test('error body is parsed: code, details, request id', () {
    final f = ApiFailure.from(
      badResponse(
        409,
        err('ESTIMATE_NOT_APPROVED', {'version': 3, 'status': 'REJECTED'}),
      ),
    );
    expect(f.code, 'ESTIMATE_NOT_APPROVED');
    expect(f.requestId, 'rid-1');
    expect(f.details['version'], 3);
    expect(
      f.userMessage,
      'You cannot start yet: the customer rejected estimate v3. '
      'Wait for a new estimate from the dispatcher.',
    );
    expect(f.isRetryable, isFalse);
  });

  test('no response: network or timeout, both retryable', () {
    final options = RequestOptions(path: '/x');
    final net = ApiFailure.from(
      DioException.connectionError(requestOptions: options, reason: 'x'),
    );
    expect(net.kind, FailureKind.network);
    expect(net.isRetryable, isTrue);
    final slow = ApiFailure.from(
      DioException.receiveTimeout(
        timeout: const Duration(seconds: 1),
        requestOptions: options,
      ),
    );
    expect(slow.kind, FailureKind.timeout);
    expect(slow.isRetryable, isTrue);
  });

  test('unknown code falls back to the server message', () {
    final f = ApiFailure.from(badResponse(409, err('SOMETHING_NEW')));
    expect(f.userMessage, 'server text');
  });

  test('times are shown in the org time zone', () {
    final t = DateTime.utc(2026, 11, 16, 4);
    expect(formatDateTime(t, 'Asia/Bishkek'), 'Mon 16 Nov, 10:00');
    expect(formatClock(t, 'UTC'), '04:00');
    expect(
      formatRange(t, DateTime.utc(2026, 11, 16, 6), 'Asia/Bishkek'),
      'Mon 16 Nov, 10:00–12:00',
    );
    // Local midnight in Bishkek is 18:00 UTC of the previous day.
    expect(
      localDateParam(DateTime.utc(2026, 11, 15, 18, 30), 'Asia/Bishkek'),
      '2026-11-16',
    );
    expect(formatDuration(19200), '5 h 20 min');
    expect(formatDuration(-2700), '45 min');
  });
}
