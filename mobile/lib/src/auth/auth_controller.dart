import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/api_error.dart';
import '../core/json.dart';
import '../offline/jobs_cache.dart';
import '../offline/local_db.dart';
import '../settings/api_settings.dart';
import 'auth_models.dart';
import 'token_store.dart';

const _selectedOrgKey = 'selected_org_id';
const _savedMeKey = 'saved_me';

/// The single source of "who is signed in, in which organization".
/// Server answers decide every transition; nothing here grants access.
class AuthController extends Notifier<AuthState> {
  @override
  AuthState build() {
    // Restoring needs async I/O; start it right after the first build.
    Future.microtask(restore);
    return const AuthRestoring();
  }

  TokenStore get _store => ref.read(tokenStoreProvider);

  /// Reads the saved token and confirms it with `GET /me`.
  Future<void> restore() async {
    state = const AuthRestoring();
    final token = await _store.read();
    if (token == null) {
      state = const SignedOut();
      return;
    }
    try {
      final r = await ref
          .read(dioProvider)
          .get<Object?>('/me', options: ownAuthOptions(token: token));
      final json = asJson(r.data);
      final me = Me.fromJson(json);
      await _rememberMe(json);
      state = SignedIn(token: token, me: me, org: _initialOrg(me));
    } on DioException catch (e) {
      final failure = ApiFailure.from(e);
      if (failure.kind == FailureKind.unauthorized) {
        await _forget();
        state = SignedOut(notice: _noticeFor(failure.code));
        return;
      }
      // MOB-04: no network on start → open the saved jobs and the outbox
      // with the last confirmed profile. This grants nothing: every queued
      // command is still checked by the server, and a 401 then signs out.
      final offline =
          failure.kind == FailureKind.network ||
          failure.kind == FailureKind.timeout;
      final saved = offline ? _savedMe() : null;
      state = saved == null
          ? AuthRestoreFailed(failure.userMessage)
          : SignedIn(token: token, me: saved, org: _initialOrg(saved));
    } on FormatException catch (e) {
      state = AuthRestoreFailed('Unexpected answer from the server: $e');
    }
  }

  /// `POST /auth/login` with `client: "mobile"` (token in the body).
  /// Throws [ApiFailure]; the state changes only on success.
  Future<void> login(String email, String password) async {
    final Json data;
    try {
      final r = await ref
          .read(dioProvider)
          .post<Object?>(
            '/auth/login',
            data: {'email': email, 'password': password, 'client': 'mobile'},
            options: ownAuthOptions(),
          );
      data = asJson(r.data);
    } on DioException catch (e) {
      throw ApiFailure.from(e);
    }
    final token = strOrNull(data, 'token');
    if (token == null) {
      throw const ApiFailure(
        kind: FailureKind.unexpected,
        serverMessage: 'The server did not return a mobile session token',
      );
    }
    final me = Me.fromJson(data);
    await _store.write(token);
    await _rememberMe({
      'user': data['user'],
      'memberships': data['memberships'],
    });
    state = SignedIn(token: token, me: me, org: _initialOrg(me));
  }

  /// Opens the organization (only technician memberships are accepted).
  Future<void> selectOrg(String orgId) async {
    final current = state;
    if (current is! SignedIn) return;
    final membership = current.me.membershipFor(orgId);
    if (membership == null) return;
    await ref.read(sharedPreferencesProvider).setString(_selectedOrgKey, orgId);
    state = current.withOrg(membership);
  }

  /// Back to the organization picker ("Switch organization").
  Future<void> clearOrg() async {
    final current = state;
    if (current is! SignedIn) return;
    await ref.read(sharedPreferencesProvider).remove(_selectedOrgKey);
    state = current.withOrg(null);
  }

  /// Revokes the session on the server (best effort) and forgets it here.
  /// Signing out works offline too: the local token is always deleted.
  Future<void> logout() async {
    final current = state;
    if (current is SignedIn) {
      // Cached jobs hold customer names and addresses: gone with the
      // session. The outbox stays until the technician decides (MOB-07).
      await JobsCache.clearUser(
        ref.read(localDatabaseProvider),
        current.me.userId,
      );
      try {
        await ref
            .read(dioProvider)
            .post<Object?>(
              '/auth/logout',
              options: ownAuthOptions(token: current.token),
            );
      } on DioException {
        // The server is unreachable or the session is already gone; the
        // token is deleted below anyway and expires on the server by itself.
      }
    }
    await _forget();
    state = const SignedOut();
  }

  /// Called by the HTTP client when the server answered 401 to a call that
  /// carried our token: expired, revoked, or the account was disabled.
  void sessionEnded(String? code) {
    if (state is! SignedIn) return;
    unawaited(_store.clear());
    state = SignedOut(notice: _noticeFor(code));
  }

  Future<void> _forget() async {
    await _store.clear();
    final prefs = ref.read(sharedPreferencesProvider);
    await prefs.remove(_selectedOrgKey);
    await prefs.remove(_savedMeKey);
  }

  /// The last `/me` the server confirmed (names and memberships, no secrets).
  Future<void> _rememberMe(Json json) => ref
      .read(sharedPreferencesProvider)
      .setString(_savedMeKey, jsonEncode(json));

  Me? _savedMe() {
    final raw = ref.read(sharedPreferencesProvider).getString(_savedMeKey);
    if (raw == null) return null;
    try {
      return Me.fromJson(asJson(jsonDecode(raw)));
    } on FormatException {
      return null;
    }
  }

  Membership? _initialOrg(Me me) {
    final saved = ref
        .read(sharedPreferencesProvider)
        .getString(_selectedOrgKey);
    if (saved != null) {
      final m = me.membershipFor(saved);
      if (m != null) return m;
    }
    final techs = me.technicianMemberships;
    return techs.length == 1 ? techs.single : null;
  }

  static String _noticeFor(String? code) => switch (code) {
    'SESSION_REVOKED' => 'Your session was ended. Sign in again.',
    'ACCOUNT_DISABLED' =>
      'Your account is disabled. Contact your administrator.',
    _ => 'Your session has expired. Sign in again.',
  };
}

final authControllerProvider = NotifierProvider<AuthController, AuthState>(
  AuthController.new,
);
