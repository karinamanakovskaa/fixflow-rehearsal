import 'package:dio/dio.dart';

/// What went wrong, grouped the way the screens react to it.
enum FailureKind {
  /// The server could not be reached at all.
  network,

  /// The server did not answer in time.
  timeout,

  /// 401: missing, expired or revoked session, or a disabled account.
  unauthorized,

  /// 403: signed in, but the role is not allowed to do this.
  forbidden,

  /// 404: does not exist or belongs to another organization.
  notFound,

  /// 409: conflict, race, illegal transition, stock, idempotency.
  conflict,

  /// 400/413/422: the server rejected the input.
  validation,

  /// 429: too many attempts.
  rateLimited,

  /// 5xx.
  server,

  /// Anything else (bad JSON, programming error).
  unexpected,
}

/// One failed API call. Every repository method throws only this type, so a
/// screen never has to know about dio.
class ApiFailure implements Exception {
  const ApiFailure({
    required this.kind,
    this.statusCode,
    this.code,
    this.serverMessage,
    this.details = const {},
    this.requestId,
  });

  /// Converts anything thrown by dio (or by JSON parsing) into a failure.
  factory ApiFailure.from(Object error) {
    if (error is ApiFailure) return error;
    if (error is! DioException) {
      return ApiFailure(kind: FailureKind.unexpected, serverMessage: '$error');
    }
    final response = error.response;
    if (response == null) {
      return switch (error.type) {
        DioExceptionType.connectionTimeout ||
        DioExceptionType.sendTimeout ||
        DioExceptionType.receiveTimeout => const ApiFailure(
          kind: FailureKind.timeout,
        ),
        DioExceptionType.cancel => const ApiFailure(
          kind: FailureKind.unexpected,
          serverMessage: 'Request canceled',
        ),
        _ => const ApiFailure(kind: FailureKind.network),
      };
    }
    final status = response.statusCode ?? 0;
    final data = response.data;
    final err = data is Map ? data['error'] : null;
    String? code;
    String? message;
    String? requestId;
    var details = const <String, Object?>{};
    if (err is Map) {
      code = err['code'] is String ? err['code'] as String : null;
      message = err['message'] is String ? err['message'] as String : null;
      requestId = err['request_id'] is String
          ? err['request_id'] as String
          : null;
      final d = err['details'];
      if (d is Map) details = d.cast<String, Object?>();
    }
    requestId ??= response.headers.value('x-request-id');
    return ApiFailure(
      kind: _kindForStatus(status),
      statusCode: status,
      code: code,
      serverMessage: message,
      details: details,
      requestId: requestId,
    );
  }

  final FailureKind kind;
  final int? statusCode;
  final String? code;
  final String? serverMessage;
  final Map<String, Object?> details;
  final String? requestId;

  /// Worth retrying the very same command (same client command id).
  bool get isRetryable =>
      kind == FailureKind.network ||
      kind == FailureKind.timeout ||
      kind == FailureKind.server;

  /// A short English sentence for the user. Never claims success.
  String get userMessage {
    final known = _messageForCode();
    if (known != null) return known;
    return switch (kind) {
      FailureKind.network =>
        'Cannot connect to the API. Check the network and the API address '
            'in Settings.',
      FailureKind.timeout => 'The server took too long to answer. Try again.',
      FailureKind.unauthorized => 'Your session has expired. Sign in again.',
      FailureKind.forbidden => 'You do not have access to this.',
      FailureKind.notFound => 'Not found, or it is no longer available to you.',
      FailureKind.rateLimited => 'Too many attempts. Wait and try again.',
      FailureKind.server =>
        'Server error (HTTP $statusCode). Nothing was saved. Try again.',
      FailureKind.conflict ||
      FailureKind.validation => serverMessage ?? 'The server refused this.',
      FailureKind.unexpected =>
        'Unexpected error${serverMessage == null ? '' : ': $serverMessage'}',
    };
  }

  String? _messageForCode() {
    int? intDetail(String key) {
      final v = details[key];
      return v is int ? v : null;
    }

    switch (code) {
      case 'INVALID_CREDENTIALS':
        return 'Wrong email or password.';
      case 'ACCOUNT_DISABLED':
        return 'This account is disabled. Contact your administrator.';
      case 'RATE_LIMITED':
        final wait = intDetail('retry_after_seconds');
        return wait == null
            ? 'Too many sign-in attempts. Wait and try again.'
            : 'Too many sign-in attempts. Try again in $wait s.';
      case 'SESSION_EXPIRED':
        return 'Your session has expired. Sign in again.';
      case 'SESSION_REVOKED':
        return 'Your session was ended. Sign in again.';
      case 'ESTIMATE_NOT_APPROVED':
        final version = intDetail('version');
        final v = version == null ? 'The estimate' : 'Estimate v$version';
        return details['status'] == 'REJECTED'
            ? 'You cannot start yet: the customer rejected ${v.toLowerCase()}. '
                  'Wait for a new estimate from the dispatcher.'
            : 'You cannot start yet: $v is waiting for the customer\'s '
                  'approval.';
      case 'COMPLETION_NOTE_REQUIRED':
        return 'Write a final note of at least 20 characters.';
      case 'COMPLETION_PHOTO_REQUIRED':
        return 'Add at least one photo of the work from this visit.';
      case 'REASON_REQUIRED':
        return 'A reason is required.';
      case 'NOTE_REQUIRED':
        return 'A note is required.';
      case 'STATUS_CHANGED':
        return 'Someone else changed this job meanwhile. The screen was '
            'refreshed; check it and try again.';
      case 'ILLEGAL_TRANSITION':
        return 'This action is no longer possible for the job\'s current '
            'status. The screen was refreshed.';
      case 'NOT_ASSIGNED_TECHNICIAN':
        return 'You are not assigned to this job (any more).';
      case 'TRANSITION_FORBIDDEN_FOR_ROLE':
      case 'FORBIDDEN_ROLE':
        return 'Your role is not allowed to do this.';
      case 'INSUFFICIENT_STOCK':
        final requested = intDetail('requested');
        final onHand = intDetail('on_hand');
        return requested == null || onHand == null
            ? 'Not enough stock. Nothing was written off.'
            : 'Not enough stock: you asked for $requested, only $onHand '
                  'left. Nothing was written off.';
      case 'REQUEST_NOT_IN_PROGRESS':
        return 'This is only possible while the work is in progress.';
      case 'REQUEST_FINAL':
        return 'The job is closed; nothing can be added any more.';
      case 'INVALID_IMAGE':
        return 'The file is not a valid JPEG, PNG or WebP image.';
      case 'IMAGE_TOO_LARGE':
        return 'The image is too large (pixel size).';
      case 'FILE_TOO_LARGE':
      case 'PAYLOAD_TOO_LARGE':
        return 'The file is larger than 10 MiB.';
      case 'IDEMPOTENCY_KEY_REUSED':
        return 'This action was already sent with different content. '
            'Start it again.';
      case 'ORG_NOT_FOUND':
        return 'You are no longer a member of this organization.';
    }
    return null;
  }

  @override
  String toString() =>
      'ApiFailure($kind, status: $statusCode, code: $code, request: $requestId)';
}

FailureKind _kindForStatus(int status) {
  if (status == 401) return FailureKind.unauthorized;
  if (status == 403) return FailureKind.forbidden;
  if (status == 404) return FailureKind.notFound;
  if (status == 409) return FailureKind.conflict;
  if (status == 429) return FailureKind.rateLimited;
  if (status == 400 || status == 413 || status == 422) {
    return FailureKind.validation;
  }
  if (status >= 500) return FailureKind.server;
  return FailureKind.unexpected;
}
