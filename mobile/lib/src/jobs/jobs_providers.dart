import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/json.dart';
import 'job_models.dart';
import 'jobs_repository.dart';

/// One filter tab of the job list, with "load more" paging.
class JobsListController extends AsyncNotifier<Paged<JobSummary>> {
  JobsListController(this.filter);

  final JobFilter filter;
  static const pageSize = 20;

  @override
  Future<Paged<JobSummary>> build() =>
      ref.watch(jobsRepositoryProvider).listJobs(filter, limit: pageSize);

  /// Appends the next page. A failure keeps the loaded items and rethrows,
  /// so the screen can show the error next to the list.
  Future<void> loadMore() async {
    final current = state.value;
    if (current == null || !current.hasMore) return;
    final next = await ref
        .read(jobsRepositoryProvider)
        .listJobs(
          filter,
          offset: current.offset + current.items.length,
          limit: pageSize,
        );
    state = AsyncData(
      Paged(
        items: [...current.items, ...next.items],
        total: next.total,
        limit: pageSize,
        offset: current.offset,
      ),
    );
  }
}

final jobsListProvider =
    AsyncNotifierProvider.family<
      JobsListController,
      Paged<JobSummary>,
      JobFilter
    >(JobsListController.new);

/// Detail + estimates + notes + materials of one job.
final jobBundleProvider = FutureProvider.autoDispose.family<JobBundle, String>(
  (ref, id) => ref.watch(jobsRepositoryProvider).loadJob(id),
);

/// After any change: the canonical state is fetched again from the server.
void refreshJob(WidgetRef ref, String id) {
  ref.invalidate(jobBundleProvider(id));
  ref.invalidate(jobsListProvider);
}
