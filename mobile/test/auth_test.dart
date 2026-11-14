import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'support/fake_api.dart';
import 'support/fixtures.dart';
import 'support/harness.dart';

/// MOB-01 sign-in / org choice / sign-out, MOB-03 session expiry.
void main() {
  Future<void> signIn(WidgetTester tester, {String password = 'pw'}) async {
    await tester.enterText(
      find.byKey(const Key('login-email')),
      'tech.a@demo.fixflow.local',
    );
    await tester.enterText(find.byKey(const Key('login-password')), password);
    await tester.tap(find.byKey(const Key('login-submit')));
    await tester.pumpAndSettle();
  }

  testWidgets('login as mobile client stores the token and sends Bearer + '
      'X-Org-Id on org calls', (tester) async {
    final api = signedInApi()
      ..reply('POST /auth/login', 200, {...meJson(), 'token': testToken});
    final h = await pumpApp(tester, api);

    await signIn(tester);

    final login = api.callsTo('POST /auth/login').single;
    expect(login.json['client'], 'mobile');
    expect(login.json['email'], 'tech.a@demo.fixflow.local');
    expect(h.tokens.token, testToken);
    // One technician membership: no picker, straight to the job list.
    expect(find.text('My jobs'), findsOneWidget);
    expect(find.text('Server room AC drips water'), findsOneWidget);
    final jobs = api.callsTo('GET /requests').first;
    expect(jobs.header('Authorization'), 'Bearer $testToken');
    expect(jobs.header('X-Org-Id'), orgA);
    expect(jobs.query['status'], [
      'SCHEDULED',
      'ACCEPTED',
      'IN_PROGRESS',
      'BLOCKED',
    ]);
  });

  testWidgets('wrong password shows the server reason and stays signed out', (
    tester,
  ) async {
    final api = signedInApi()
      ..on(
        'POST /auth/login',
        (_) => FakeReply.error(401, 'INVALID_CREDENTIALS'),
      );
    final h = await pumpApp(tester, api);

    await signIn(tester, password: 'wrong');

    expect(find.text('Wrong email or password.'), findsOneWidget);
    expect(find.byKey(const Key('login-submit')), findsOneWidget);
    expect(h.tokens.token, isNull);
    expect(api.callsTo('GET /requests'), isEmpty);
  });

  testWidgets('a saved token is confirmed with GET /me on start', (
    tester,
  ) async {
    final api = signedInApi();
    await pumpApp(tester, api, token: testToken);

    expect(
      api.callsTo('GET /me').single.header('Authorization'),
      'Bearer $testToken',
    );
    expect(find.text('My jobs'), findsOneWidget);
  });

  testWidgets('a saved token the server no longer accepts → login with a '
      'notice, token deleted', (tester) async {
    final api = signedInApi()
      ..on('GET /me', (_) => FakeReply.error(401, 'SESSION_EXPIRED'));
    final h = await pumpApp(tester, api, token: testToken);

    expect(find.byKey(const Key('login-notice')), findsOneWidget);
    expect(
      find.text('Your session has expired. Sign in again.'),
      findsOneWidget,
    );
    expect(h.tokens.token, isNull);
  });

  testWidgets('no network on start keeps the token and offers retry', (
    tester,
  ) async {
    final api = signedInApi()..offline = true;
    final h = await pumpApp(tester, api, token: testToken);

    expect(find.byKey(const Key('restore-failed')), findsOneWidget);
    expect(h.tokens.token, testToken);

    api.offline = false;
    await tester.tap(find.byKey(const Key('state-action')));
    await tester.pumpAndSettle();
    expect(find.text('My jobs'), findsOneWidget);
  });

  testWidgets('401 SESSION_REVOKED on any screen signs out with the reason', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    expect(find.text('My jobs'), findsOneWidget);

    api.on(
      'GET /requests/$jobId',
      (_) => FakeReply.error(401, 'SESSION_REVOKED'),
    );
    await openJob(tester);

    expect(find.byKey(const Key('login-notice')), findsOneWidget);
    expect(find.text('Your session was ended. Sign in again.'), findsOneWidget);
    expect(find.text('Job'), findsNothing, reason: 'detail screen closed');
    expect(h.tokens.token, isNull);
  });

  testWidgets('two technician orgs → picker; the chosen org goes into '
      'X-Org-Id; non-technician roles are not offered', (tester) async {
    final api = signedInApi(
      me: meJson(
        memberships: [
          membership(orgA, 'Ala-Too Service'),
          membership(orgB, 'Bishkek Repairs'),
          membership('33', 'Other Org', role: 'DISPATCHER'),
        ],
      ),
    );
    await pumpApp(tester, api, token: testToken);

    expect(find.text('Choose organization'), findsOneWidget);
    expect(find.text('dispatcher — not available in this app'), findsOneWidget);
    expect(api.callsTo('GET /requests'), isEmpty);

    await tester.tap(find.byKey(const Key('org-$orgB')));
    await tester.pumpAndSettle();
    expect(api.callsTo('GET /requests').last.header('X-Org-Id'), orgB);

    // Switch organization from the profile: back to the picker, then org A.
    await tester.tap(find.byKey(const Key('tab-profile')));
    await tester.pumpAndSettle();
    await tapVisible(tester, find.byKey(const Key('switch-org')));
    expect(find.text('Choose organization'), findsOneWidget);
    await tester.tap(find.byKey(const Key('org-$orgA')));
    await tester.pumpAndSettle();
    expect(api.callsTo('GET /requests').last.header('X-Org-Id'), orgA);
  });

  testWidgets('a user without technician membership cannot open any org', (
    tester,
  ) async {
    final api = signedInApi(
      me: meJson(
        memberships: [membership(orgA, 'Ala-Too', role: 'DISPATCHER')],
      ),
    );
    await pumpApp(tester, api, token: testToken);

    expect(find.byKey(const Key('no-technician-membership')), findsOneWidget);
    expect(api.callsTo('GET /requests'), isEmpty);
  });

  testWidgets('sign out revokes the session on the server and deletes the '
      'token', (tester) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);

    await tester.tap(find.byKey(const Key('tab-profile')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('profile-name')), findsOneWidget);
    await tapVisible(tester, find.byKey(const Key('logout')));
    await tester.tap(find.byKey(const Key('confirm-logout')));
    await tester.pumpAndSettle();

    expect(
      api.callsTo('POST /auth/logout').single.header('Authorization'),
      'Bearer $testToken',
    );
    expect(h.tokens.token, isNull);
    expect(find.byKey(const Key('login-submit')), findsOneWidget);
  });

  testWidgets('sign out works offline too (local token is deleted)', (
    tester,
  ) async {
    final api = signedInApi();
    final h = await pumpApp(tester, api, token: testToken);
    await tester.tap(find.byKey(const Key('tab-profile')));
    await tester.pumpAndSettle();

    api.offline = true;
    await tapVisible(tester, find.byKey(const Key('logout')));
    await tester.tap(find.byKey(const Key('confirm-logout')));
    await tester.pumpAndSettle();

    expect(h.tokens.token, isNull);
    expect(find.byKey(const Key('login-submit')), findsOneWidget);
  });
}
