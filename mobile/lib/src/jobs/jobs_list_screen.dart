import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api_client.dart';
import '../core/app_theme.dart';
import '../core/time_format.dart';
import '../core/ui_states.dart';
import '../offline/offline_widgets.dart';
import 'job_detail_screen.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';

class JobsListScreen extends ConsumerStatefulWidget {
  const JobsListScreen({super.key});

  @override
  ConsumerState<JobsListScreen> createState() => _JobsListScreenState();
}

class _JobsListScreenState extends ConsumerState<JobsListScreen> {
  JobFilter _filter = JobFilter.active;
  bool _loadingMore = false;

  Future<void> _loadMore() async {
    setState(() => _loadingMore = true);
    try {
      await ref.read(jobsListProvider(_filter).notifier).loadMore();
    } on Exception catch (e) {
      if (mounted) await showFailureDialog(context, e, title: 'Not loaded');
    } finally {
      if (mounted) setState(() => _loadingMore = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(apiSessionProvider);
    final jobs = ref.watch(jobsListProvider(_filter));
    final zone = session?.org.timezone ?? 'Asia/Bishkek';

    return Scaffold(
      appBar: AppBar(
        title: const Text('My jobs'),
        actions: const [PendingSyncButton()],
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(56),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            child: SegmentedButton<JobFilter>(
              key: const Key('job-filter'),
              segments: const [
                ButtonSegment(value: JobFilter.active, label: Text('Open')),
                ButtonSegment(value: JobFilter.done, label: Text('Done')),
                ButtonSegment(value: JobFilter.all, label: Text('All')),
              ],
              selected: {_filter},
              onSelectionChanged: (s) => setState(() => _filter = s.single),
            ),
          ),
        ),
      ),
      body: RefreshIndicator(
        onRefresh: () => ref.refresh(jobsListProvider(_filter).future),
        child: jobs.when(
          loading: () => const LoadingView(label: 'Loading jobs…'),
          error: (e, _) => FailureView(
            error: e,
            onRetry: () => ref.invalidate(jobsListProvider(_filter)),
          ),
          data: (page) {
            if (page.items.isEmpty) {
              return EmptyView(
                title: switch (_filter) {
                  JobFilter.active => 'No open jobs',
                  JobFilter.done => 'No finished jobs yet',
                  JobFilter.all => 'No jobs',
                },
                message: page.cachedAt == null
                    ? 'Pull down to refresh.'
                    : 'Offline copy. Pull down to refresh when online.',
              );
            }
            // Offline: the first row says how old the phone's copy is.
            final header = page.cachedAt == null ? 0 : 1;
            return ListView.builder(
              key: const Key('jobs-list'),
              physics: const AlwaysScrollableScrollPhysics(),
              itemCount: header + page.items.length + (page.hasMore ? 1 : 0),
              itemBuilder: (context, index) {
                if (header == 1 && index == 0) {
                  return CachedAtLine(cachedAt: page.cachedAt!);
                }
                final i = index - header;
                if (i == page.items.length) {
                  return Padding(
                    padding: const EdgeInsets.all(16),
                    child: OutlinedButton(
                      key: const Key('load-more'),
                      onPressed: _loadingMore ? null : _loadMore,
                      child: Text(
                        _loadingMore
                            ? 'Loading…'
                            : 'Load more (${page.total - page.items.length} left)',
                      ),
                    ),
                  );
                }
                return _JobTile(job: page.items[i], zone: zone);
              },
            );
          },
        ),
      ),
    );
  }
}

class _JobTile extends StatelessWidget {
  const _JobTile({required this.job, required this.zone});

  final JobSummary job;
  final String zone;

  @override
  Widget build(BuildContext context) {
    final due = job.slaDueAt;
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
      child: ListTile(
        key: Key('job-${job.id}'),
        contentPadding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        title: Text(
          job.title,
          style: Theme.of(context).textTheme.titleMedium
              ?.copyWith(fontWeight: FontWeight.w600),
        ),
        // The status sits under the text, not as a trailing chip, so a long
        // title is never squeezed on a narrow phone.
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const SizedBox(height: 4),
            Text(
              [
                '${job.propertyName} · ${job.address}',
                '${job.categoryName} · ${priorityLabel(job.priority)} priority',
                if (due != null)
                  'SLA ${slaLabel(job.slaStatus)} · due ${formatDateTime(due, zone)}',
              ].join('\n'),
            ),
            const SizedBox(height: 8),
            StatusChip(status: job.status),
          ],
        ),
        onTap: () => Navigator.of(context).push(
          MaterialPageRoute<void>(builder: (_) => JobDetailScreen(id: job.id)),
        ),
      ),
    );
  }
}

class StatusChip extends StatelessWidget {
  const StatusChip({super.key, required this.status});

  final String status;

  @override
  Widget build(BuildContext context) => LabelChip(
    style: statusStyle(status, Theme.of(context).brightness),
    label: statusLabel(status),
  );
}
