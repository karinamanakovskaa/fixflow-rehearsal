import 'package:fixflow_technician/src/core/app_theme.dart';
import 'package:fixflow_technician/src/jobs/job_detail_screen.dart';
import 'package:fixflow_technician/src/jobs/job_models.dart';
import 'package:fixflow_technician/src/jobs/jobs_list_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'support/fixtures.dart';
import 'support/harness.dart';

/// Fixes from the manual check: last visit, history wording, password toggle,
/// web colors with light/dark theme, status chips, the big bottom action.
void main() {
  group('theme', () {
    test('status chips have readable text in light and dark (WCAG AA)', () {
      for (final brightness in Brightness.values) {
        for (final status in allStatuses) {
          final s = statusStyle(status, brightness);
          expect(
            contrastRatio(s.foreground, s.background),
            greaterThanOrEqualTo(4.5),
            reason: '$status in $brightness',
          );
        }
        for (final p in ['LOW', 'NORMAL', 'HIGH']) {
          final s = priorityStyle(p, brightness);
          expect(contrastRatio(s.foreground, s.background), greaterThan(4.5));
        }
        for (final sla in ['ON_TRACK', 'AT_RISK', 'OVERDUE']) {
          final s = slaStyle(sla, brightness);
          expect(contrastRatio(s.foreground, s.background), greaterThan(4.5));
        }
        final scheme = buildAppTheme(brightness).colorScheme;
        expect(
          contrastRatio(scheme.onPrimary, scheme.primary),
          greaterThan(4.5),
        );
        expect(contrastRatio(scheme.onSurface, scheme.surface), greaterThan(7));
        expect(
          contrastRatio(scheme.onSurfaceVariant, scheme.surface),
          greaterThan(4.5),
        );
      }
    });

    test('uses the web primary color', () {
      expect(
        buildAppTheme(Brightness.light).colorScheme.primary,
        Brand.primary,
      );
      expect(
        buildAppTheme(Brightness.dark).colorScheme.primary,
        Brand.primaryDark,
      );
    });

    testWidgets('every status chip shows an icon and a text label', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: buildAppTheme(Brightness.light),
          home: Scaffold(
            body: Wrap(
              children: [for (final s in allStatuses) StatusChip(status: s)],
            ),
          ),
        ),
      );
      for (final s in allStatuses) {
        final chip = find.widgetWithText(StatusChip, statusLabel(s));
        expect(chip, findsOneWidget, reason: s);
        expect(
          find.descendant(of: chip, matching: find.byType(Icon)),
          findsOneWidget,
          reason: s,
        );
      }
    });

    testWidgets('follows the phone dark mode', (tester) async {
      tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
      addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);
      await pumpApp(tester, signedInApi(), token: testToken);
      await openJob(tester);
      final context = tester.element(find.byKey(const Key('job-detail')));
      expect(Theme.of(context).brightness, Brightness.dark);
      expect(Theme.of(context).scaffoldBackgroundColor, Brand.backgroundDark);
    });
  });

  group('job detail layout', () {
    testWidgets('the next step is a large button at the bottom of the screen', (
      tester,
    ) async {
      await pumpApp(tester, signedInApi(), token: testToken);
      await openJob(tester);
      // Not inside the scrolling list: it stays in reach while scrolling.
      expect(
        find.descendant(
          of: find.byKey(const Key('job-detail')),
          matching: find.byKey(const Key('action-COMPLETED')),
        ),
        findsNothing,
      );
      expect(find.byKey(const Key('action-COMPLETED')), findsOneWidget);
      final complete = tester.getRect(
        find.byKey(const Key('action-COMPLETED')),
      );
      final screen = tester.getRect(find.byType(Scaffold).last);
      expect(complete.height, greaterThanOrEqualTo(56));
      expect(complete.bottom, greaterThan(screen.bottom - 100));
      expect(complete.width, greaterThan(screen.width - 40));
      // "Blocked" is a secondary action in the Actions card, not the main one.
      expect(
        find.descendant(
          of: find.byKey(const Key('job-detail')),
          matching: find.byKey(const Key('action-BLOCKED')),
        ),
        findsOneWidget,
      );
    });

    testWidgets('sections are cards with an icon', (tester) async {
      await pumpApp(tester, signedInApi(), token: testToken);
      await openJob(tester);
      for (final title in ['Visit', 'Where']) {
        final card = find.ancestor(
          of: find.text(title),
          matching: find.byType(Card),
        );
        expect(card, findsOneWidget, reason: title);
        expect(
          find.descendant(of: card, matching: find.byType(Icon)),
          findsWidgets,
        );
      }
    });

    testWidgets('a completed job shows its last visit, not "no visit"', (
      tester,
    ) async {
      final detail = jobDetail(status: 'COMPLETED', allowed: [])
        ..['current_assignment'] = null
        ..['last_visit'] = {
          'id': 'as1',
          'technician_id': 't1',
          'technician_name': 'Timur Technician',
          'start_at': '2026-11-16T04:00:00Z',
          'end_at': '2026-11-16T06:00:00Z',
          'status': 'COMPLETED',
          'has_completion_photo': true,
        };
      final api = signedInApi()..reply('GET /requests/$jobId', 200, detail);
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);

      expect(find.text('Mon 16 Nov, 10:00–12:00'), findsOneWidget);
      expect(find.text('Technician: Timur Technician'), findsOneWidget);
      expect(find.text('Visit completed'), findsOneWidget);
      expect(find.text('No visit planned.'), findsNothing);
      expect(find.textContaining('No active visit'), findsNothing);
    });
  });

  group('history', () {
    test('a note is "Note — author", never "Note note"', () {
      final note = TimelineEntry.fromJson({
        'at': '2026-11-16T05:00:00Z',
        'kind': 'NOTE',
        'actor_name': 'Timur Technician',
        'summary': 'Note',
        'details': {'body': 'Replaced the filter', 'visibility': 'PUBLIC'},
      });
      expect(historyLine(note), 'Note — Timur Technician');
      expect(note.body, 'Replaced the filter');
    });

    test('a status change names the new status in words', () {
      final change = TimelineEntry.fromJson({
        'at': '2026-11-16T05:00:00Z',
        'kind': 'STATUS_CHANGED',
        'actor_name': 'Timur Technician',
        'summary': 'Status ACCEPTED -> IN_PROGRESS',
        'details': {'from_status': 'ACCEPTED', 'to_status': 'IN_PROGRESS'},
      });
      expect(historyLine(change), 'Status: In progress — Timur Technician');
    });

    testWidgets('the job history shows the note text once', (tester) async {
      final detail = jobDetail()
        ..['timeline'] = [
          {
            'at': '2026-11-16T05:00:00Z',
            'kind': 'NOTE',
            'actor_name': 'Timur Technician',
            'summary': 'Note',
            'details': {'body': 'Replaced the filter'},
          },
        ];
      final api = signedInApi()..reply('GET /requests/$jobId', 200, detail);
      await pumpApp(tester, api, token: testToken);
      await openJob(tester);
      await scrollJobTo(tester, find.text('Note — Timur Technician'));
      expect(find.text('Note — Timur Technician'), findsOneWidget);
      expect(find.textContaining('Note note'), findsNothing);
      expect(find.text('“Replaced the filter”'), findsOneWidget);
    });
  });

  group('sign-in', () {
    testWidgets('the password can be shown and hidden', (tester) async {
      await pumpApp(tester, signedInApi());
      await tester.enterText(find.byKey(const Key('login-password')), 'pw-1');
      EditableText field() => tester.widget<EditableText>(
        find.descendant(
          of: find.byKey(const Key('login-password')),
          matching: find.byType(EditableText),
        ),
      );
      expect(field().obscureText, isTrue);
      expect(find.byTooltip('Show password'), findsOneWidget);

      await tester.tap(find.byKey(const Key('login-password-toggle')));
      await tester.pump();
      expect(field().obscureText, isFalse);
      expect(find.byTooltip('Hide password'), findsOneWidget);

      await tester.tap(find.byKey(const Key('login-password-toggle')));
      await tester.pump();
      expect(field().obscureText, isTrue);
    });
  });
}
