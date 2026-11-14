import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:uuid/uuid.dart';

import '../core/ui_states.dart';
import '../offline/offline_widgets.dart';
import 'job_models.dart';
import 'jobs_providers.dart';
import 'jobs_repository.dart';

final _stockItemsProvider = FutureProvider.autoDispose
    .family<List<StockItem>, String>(
      (ref, query) =>
          ref.watch(jobsRepositoryProvider).listStockItems(query: query),
    );

/// Write off materials for an IN_PROGRESS job. The stock check is atomic on
/// the server; the numbers here are only a hint.
class UseMaterialScreen extends ConsumerStatefulWidget {
  const UseMaterialScreen({super.key, required this.jobId});

  final String jobId;

  @override
  ConsumerState<UseMaterialScreen> createState() => _UseMaterialScreenState();
}

class _UseMaterialScreenState extends ConsumerState<UseMaterialScreen> {
  String _query = '';
  bool _sending = false;

  Future<void> _use(StockItem item) async {
    final quantity = await showDialog<int>(
      context: context,
      builder: (_) => _QuantityDialog(item: item),
    );
    if (quantity == null || !mounted) return;

    final command = MaterialCommand(
      clientCommandId: const Uuid().v4(),
      itemId: item.id,
      quantity: quantity,
    );
    setState(() => _sending = true);
    try {
      while (true) {
        try {
          final usage = await ref
              .read(jobsRepositoryProvider)
              .useMaterial(widget.jobId, command);
          if (!mounted) return;
          refreshJob(ref, widget.jobId);
          final left = usage.onHandAfter == null
              ? ''
              : ' Left in stock: ${usage.onHandAfter}.';
          showSuccess(
            context,
            'Written off: ${usage.quantity} ${usage.unit} '
            '${usage.itemCode}.$left',
          );
          Navigator.of(context).pop();
          return;
        } on Exception catch (e) {
          if (!mounted) return;
          // Nothing is in flight while the user reads the reason.
          setState(() => _sending = false);
          // Retry keeps the same client command id → one write-off only.
          if (!await askRetry(context, e) || !mounted) {
            ref.invalidate(_stockItemsProvider);
            return;
          }
          setState(() => _sending = true);
        }
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final items = ref.watch(_stockItemsProvider(_query));
    // MOB-08: the stock check is atomic on the server, so never offline.
    final offline = isOffline(ref);
    return Scaffold(
      appBar: AppBar(title: const Text('Use material')),
      body: Column(
        children: [
          if (offline)
            const OnlineOnlyNotice(
              text:
                  'Offline: writing off materials needs a connection. The '
                  'server checks the stock at that moment.',
            ),
          Padding(
            padding: const EdgeInsets.all(12),
            child: TextField(
              key: const Key('material-search'),
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search),
                labelText: 'Search by code or name',
                border: OutlineInputBorder(),
              ),
              onSubmitted: (v) => setState(() => _query = v.trim()),
            ),
          ),
          if (_sending) const LinearProgressIndicator(),
          Expanded(
            child: items.when(
              loading: () => const LoadingView(label: 'Loading stock…'),
              error: (e, _) => FailureView(
                error: e,
                onRetry: () => ref.invalidate(_stockItemsProvider(_query)),
              ),
              data: (list) => list.isEmpty
                  ? const EmptyView(title: 'No items found')
                  : ListView(
                      children: [
                        for (final item in list)
                          ListTile(
                            key: Key('item-${item.code}'),
                            enabled: !_sending && !offline,
                            title: Text('${item.code} · ${item.name}'),
                            subtitle: Text(
                              'In stock: ${item.onHand} ${item.unit} · '
                              '${item.unitPriceDisplay} per ${item.unit}',
                            ),
                            trailing: const Icon(Icons.remove_circle_outline),
                            onTap: () => _use(item),
                          ),
                      ],
                    ),
            ),
          ),
        ],
      ),
    );
  }
}

class _QuantityDialog extends StatefulWidget {
  const _QuantityDialog({required this.item});

  final StockItem item;

  @override
  State<_QuantityDialog> createState() => _QuantityDialogState();
}

class _QuantityDialogState extends State<_QuantityDialog> {
  final _controller = TextEditingController(text: '1');
  String? _error;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _submit() {
    final q = int.tryParse(_controller.text.trim());
    if (q == null || q <= 0) {
      setState(() => _error = 'Enter a whole number above 0');
      return;
    }
    Navigator.of(context).pop(q);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text('${widget.item.code} · ${widget.item.name}'),
    content: TextField(
      key: const Key('material-quantity'),
      controller: _controller,
      autofocus: true,
      keyboardType: TextInputType.number,
      decoration: InputDecoration(
        labelText: 'Quantity (${widget.item.unit})',
        helperText: 'In stock: ${widget.item.onHand}',
        errorText: _error,
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.of(context).pop(),
        child: const Text('Cancel'),
      ),
      FilledButton(
        key: const Key('material-confirm'),
        onPressed: _submit,
        child: const Text('Write off'),
      ),
    ],
  );
}
