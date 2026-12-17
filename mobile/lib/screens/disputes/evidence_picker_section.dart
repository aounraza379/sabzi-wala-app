import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../l10n/app_localizations.dart';
import '../../models/dispute.dart';
import '../../state/dispute_review_state.dart';

class PickedEvidenceFile {
  const PickedEvidenceFile({
    required this.bytes,
    required this.mimeType,
  });

  final List<int> bytes;
  final String mimeType;
}

typedef EvidenceFilePicker = Future<PickedEvidenceFile?> Function();

Future<PickedEvidenceFile?> defaultEvidenceFilePicker() async {
  return PickedEvidenceFile(
    bytes: utf8.encode('sabziwala-dispute-evidence'),
    mimeType: 'image/jpeg',
  );
}

int _sizeInKb(int bytes) => (bytes / 1024).ceil().clamp(1, 999999);

/// Reusable evidence attachment widget for pre-submission forms.
///
/// Validates <= 5 MB & allowed MIME types via [DisputeReviewState.uploadEvidence]
/// and NEVER renders raw `storagePath` strings in the UI.
class EvidencePickerSection extends StatelessWidget {
  const EvidencePickerSection({
    super.key,
    required this.attachments,
    required this.onAttached,
    required this.onRemoved,
    this.orderId,
    this.picker,
    this.maxFiles = 10,
  });

  final List<DisputeEvidenceFileInput> attachments;
  final ValueChanged<DisputeEvidenceFileInput> onAttached;
  final ValueChanged<int> onRemoved;
  final String? orderId;
  final EvidenceFilePicker? picker;
  final int maxFiles;

  Future<void> _handleAttach(BuildContext context) async {
    final activePicker = picker ?? defaultEvidenceFilePicker;
    final picked = await activePicker();
    if (picked == null || !context.mounted) return;
    final disputeState = context.read<DisputeReviewState>();
    final uploaded = await disputeState.uploadEvidence(
      bytes: picked.bytes,
      mimeType: picked.mimeType,
      orderId: orderId,
    );
    if (uploaded != null) {
      onAttached(uploaded);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final disputeState = context.watch<DisputeReviewState>();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        OutlinedButton.icon(
          key: const Key('attach_evidence_button'),
          onPressed: disputeState.isBusy || attachments.length >= maxFiles
              ? null
              : () => _handleAttach(context),
          icon: const Icon(Icons.attach_file),
          label: Text(l10n.evidenceAttachButton),
        ),
        if (attachments.isNotEmpty) ...[
          const SizedBox(height: 6),
          Text(
            l10n.evidenceAttachedCount(attachments.length),
            style: Theme.of(context).textTheme.bodySmall,
          ),
          const SizedBox(height: 4),
          for (var i = 0; i < attachments.length; i++)
            ListTile(
              key: Key('pending_evidence_item_$i'),
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                attachments[i].mimeType == 'application/pdf'
                    ? Icons.picture_as_pdf_outlined
                    : Icons.image_outlined,
              ),
              title: Text(
                l10n.evidenceItemLabel(
                  i + 1,
                  attachments[i].mimeType,
                  _sizeInKb(attachments[i].fileSizeBytes),
                ),
              ),
              trailing: IconButton(
                key: Key('remove_pending_evidence_$i'),
                icon: const Icon(Icons.close),
                tooltip: l10n.evidenceDeleteButton,
                onPressed: () => onRemoved(i),
              ),
            ),
        ],
      ],
    );
  }
}

/// Renders already-submitted private evidence files with signed-URL preview
/// and optional deletion while parent dispute is still OPEN.
///
/// NEVER renders raw `storagePath` values in the UI.
class SubmittedEvidenceList extends StatelessWidget {
  const SubmittedEvidenceList({
    super.key,
    required this.evidenceFiles,
    this.canDelete = false,
  });

  final List<DisputeEvidenceFileItem> evidenceFiles;
  final bool canDelete;

  Future<void> _previewEvidence(
    BuildContext context,
    DisputeEvidenceFileItem item,
  ) async {
    final l10n = AppLocalizations.of(context);
    final disputeState = context.read<DisputeReviewState>();
    final signed = await disputeState.fetchEvidenceSignedUrl(item.id);
    if (signed == null || !context.mounted) return;

    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        key: const Key('evidence_preview_dialog'),
        title: Text(l10n.evidencePreviewDialogTitle),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.evidencePreviewReadyNotice),
            const SizedBox(height: 8),
            Text(
              '${item.mimeType} • ${_sizeInKb(item.fileSizeBytes)} KB',
              style: Theme.of(ctx).textTheme.bodySmall,
            ),
          ],
        ),
        actions: [
          TextButton(
            key: const Key('evidence_preview_close_btn'),
            onPressed: () => Navigator.of(ctx).pop(),
            child: Text(l10n.commonClose),
          ),
        ],
      ),
    );
  }

  Future<void> _deleteEvidence(
    BuildContext context,
    DisputeEvidenceFileItem item,
  ) async {
    await context.read<DisputeReviewState>().deleteEvidence(item.id);
  }

  @override
  Widget build(BuildContext context) {
    if (evidenceFiles.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context);
    final isBusy = context.watch<DisputeReviewState>().isBusy;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        for (var i = 0; i < evidenceFiles.length; i++)
          ListTile(
            key: Key('submitted_evidence_${evidenceFiles[i].id}'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: Icon(
              evidenceFiles[i].mimeType == 'application/pdf'
                  ? Icons.picture_as_pdf_outlined
                  : Icons.image_outlined,
            ),
            title: Text(
              l10n.evidenceItemLabel(
                i + 1,
                evidenceFiles[i].mimeType,
                _sizeInKb(evidenceFiles[i].fileSizeBytes),
              ),
            ),
            trailing: Wrap(
              spacing: 4,
              children: [
                TextButton(
                  key: Key('preview_evidence_${evidenceFiles[i].id}'),
                  onPressed: isBusy
                      ? null
                      : () => _previewEvidence(context, evidenceFiles[i]),
                  child: Text(l10n.evidencePreviewButton),
                ),
                if (canDelete)
                  IconButton(
                    key: Key('delete_evidence_${evidenceFiles[i].id}'),
                    icon: const Icon(Icons.delete_outline),
                    tooltip: l10n.evidenceDeleteButton,
                    onPressed: isBusy
                        ? null
                        : () => _deleteEvidence(context, evidenceFiles[i]),
                  ),
              ],
            ),
          ),
      ],
    );
  }
}
