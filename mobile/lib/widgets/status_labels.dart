import '../l10n/app_localizations.dart';

/// Maps backend shop status / closed-reason enum codes into friendly localized
/// labels so raw strings like `OUTSIDE_OPENING_HOURS` never appear in the UI.
String friendlyShopStatusLabel(String? rawStatus, AppLocalizations l10n) {
  final trimmed = rawStatus?.trim() ?? '';
  if (trimmed.isEmpty) {
    return l10n.closedBadge;
  }

  switch (trimmed.toUpperCase()) {
    case 'OPEN':
      return l10n.openBadge;
    case 'OUTSIDE_OPENING_HOURS':
      return l10n.closedBadge;
    case 'MANUAL_CLOSED':
    case 'SELLER_UNAVAILABLE':
    case 'TEMP_CLOSED':
    case 'TEMPORARILY_CLOSED':
      return l10n.temporarilyClosedBadge;
    default:
      final words = trimmed
          .split(RegExp(r'[_\s]+'))
          .where((w) => w.isNotEmpty)
          .map(
            (w) => w.length == 1
                ? w.toUpperCase()
                : '${w[0].toUpperCase()}${w.substring(1).toLowerCase()}',
          )
          .toList();
      return words.isEmpty ? l10n.closedBadge : words.join(' ');
  }
}
