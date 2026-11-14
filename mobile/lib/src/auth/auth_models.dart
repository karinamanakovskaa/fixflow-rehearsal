import '../core/json.dart';

const technicianRole = 'TECHNICIAN';

class Membership {
  const Membership({
    required this.membershipId,
    required this.organizationId,
    required this.organizationName,
    required this.timezone,
    required this.role,
  });

  factory Membership.fromJson(Json json) => Membership(
    membershipId: str(json, 'membership_id'),
    organizationId: str(json, 'organization_id'),
    organizationName: str(json, 'organization_name'),
    timezone: strOrNull(json, 'timezone') ?? 'Asia/Bishkek',
    role: str(json, 'role'),
  );

  final String membershipId;
  final String organizationId;
  final String organizationName;

  /// IANA zone of the organization; all times are shown in it.
  final String timezone;
  final String role;

  bool get isTechnician => role == technicianRole;
}

/// `GET /me` (and the login response without the token).
class Me {
  const Me({
    required this.userId,
    required this.email,
    required this.fullName,
    required this.memberships,
  });

  factory Me.fromJson(Json json) {
    final user = asJson(json['user']);
    return Me(
      userId: str(user, 'id'),
      email: str(user, 'email'),
      fullName: str(user, 'full_name'),
      memberships: asJsonList(json['memberships'])
          .map(Membership.fromJson)
          .toList(),
    );
  }

  final String userId;
  final String email;
  final String fullName;
  final List<Membership> memberships;

  /// This is the technician app: only technician memberships can be opened.
  List<Membership> get technicianMemberships =>
      memberships.where((m) => m.isTechnician).toList();

  Membership? membershipFor(String orgId) {
    for (final m in technicianMemberships) {
      if (m.organizationId == orgId) return m;
    }
    return null;
  }
}

sealed class AuthState {
  const AuthState();
}

/// Reading the saved token and asking the server who we are.
class AuthRestoring extends AuthState {
  const AuthRestoring();
}

/// A token is saved but the server could not confirm it (no network,
/// server down). The token is kept; the user can retry or sign out.
class AuthRestoreFailed extends AuthState {
  const AuthRestoreFailed(this.message);
  final String message;
}

class SignedOut extends AuthState {
  const SignedOut({this.notice});

  /// Why the user is on the login screen, e.g. "Your session has expired".
  final String? notice;
}

class SignedIn extends AuthState {
  const SignedIn({required this.token, required this.me, this.org});

  final String token;
  final Me me;

  /// Selected technician membership; null → the org picker is shown.
  final Membership? org;

  SignedIn withOrg(Membership? value) =>
      SignedIn(token: token, me: me, org: value);
}
