import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/validators.dart';
import '../l10n/app_localizations.dart';
import '../models/json_helpers.dart';
import '../state/app_state.dart';
import '../state/customer_state.dart';
import '../widgets/brand_background.dart';
import 'customer/checkout_screen.dart';

/// User Profile screen for viewing/editing Full Name, Contact Phone, and
/// (when the user has the `customer` role) managing Saved Addresses.
class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  final _formKey = GlobalKey<FormState>();
  final _fullNameCtrl = TextEditingController();
  final _phoneCtrl = TextEditingController();
  bool _initialized = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final authMe = context.read<AppState>().authMe;
      if (authMe != null && authMe.roles.contains('customer')) {
        context.read<CustomerState>().loadAddresses();
      }
    });
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_initialized) {
      final authMe = context.read<AppState>().authMe;
      _fullNameCtrl.text = authMe?.fullName ?? '';
      _phoneCtrl.text = authMe?.contactPhone ?? '';
      _initialized = true;
    }
  }

  @override
  void dispose() {
    _fullNameCtrl.dispose();
    _phoneCtrl.dispose();
    super.dispose();
  }

  Future<void> _saveProfile() async {
    final l10n = AppLocalizations.of(context);
    if (!(_formKey.currentState?.validate() ?? false)) return;

    final appState = context.read<AppState>();
    final ok = await appState.updateProfile(
      fullName: _fullNameCtrl.text.trim(),
      contactPhone: _phoneCtrl.text.trim().isEmpty
          ? null
          : _phoneCtrl.text.trim(),
    );
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          ok
              ? l10n.profileSavedSuccess
              : (appState.errorMessage ?? l10n.unexpectedError),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final appState = context.watch<AppState>();
    final customerState = context.watch<CustomerState>();
    final authMe = appState.authMe;
    final hasCustomerRole = authMe?.roles.contains('customer') ?? false;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.profileTitle)),
      body: BrandBackground(
        subtle: true,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              key: const Key('profile_theme_card'),
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      l10n.themeSectionTitle,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 12),
                    SegmentedButton<ThemeMode>(
                      key: const Key('profile_theme_selector'),
                      segments: [
                        ButtonSegment<ThemeMode>(
                          value: ThemeMode.system,
                          icon: const Icon(Icons.brightness_auto_outlined),
                          label: Text(l10n.themeSystemOption),
                        ),
                        ButtonSegment<ThemeMode>(
                          value: ThemeMode.light,
                          icon: const Icon(Icons.light_mode_outlined),
                          label: Text(l10n.themeLightOption),
                        ),
                        ButtonSegment<ThemeMode>(
                          value: ThemeMode.dark,
                          icon: const Icon(Icons.dark_mode_outlined),
                          label: Text(l10n.themeDarkOption),
                        ),
                      ],
                      selected: <ThemeMode>{appState.themeMode},
                      onSelectionChanged: (selection) {
                        if (selection.isNotEmpty) {
                          appState.setThemeMode(selection.first);
                        }
                      },
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
            Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (authMe?.email != null && authMe!.email!.isNotEmpty) ...[
                      Text(
                        authMe.email!,
                        style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                              color: Theme.of(context)
                                  .colorScheme
                                  .onSurfaceVariant,
                            ),
                      ),
                      const SizedBox(height: 12),
                    ],
                    TextFormField(
                      key: const Key('profile_full_name_field'),
                      controller: _fullNameCtrl,
                      decoration: InputDecoration(labelText: l10n.fullNameLabel),
                      validator: (v) => (v == null || v.trim().isEmpty)
                          ? l10n.fullNameRequired
                          : null,
                    ),
                    const SizedBox(height: 12),
                    TextFormField(
                      key: const Key('profile_contact_phone_field'),
                      controller: _phoneCtrl,
                      keyboardType: TextInputType.phone,
                      inputFormatters: pkPhoneInputFormatters,
                      decoration: InputDecoration(
                        labelText: l10n.contactPhoneLabel,
                        hintText: l10n.phoneHint,
                      ),
                      validator: (v) => validatePkPhone(
                        v,
                        errorMessage: l10n.invalidPhoneError,
                        allowEmpty: true,
                      ),
                    ),
                    const SizedBox(height: 16),
                    FilledButton(
                      key: const Key('profile_save_btn'),
                      onPressed: appState.isBusy ? null : _saveProfile,
                      child: appState.isBusy
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : Text(l10n.commonSave),
                    ),
                  ],
                ),
              ),
            ),
          ),
          if (hasCustomerRole && authMe != null) ...[
            const SizedBox(height: 16),
            _CodTrustCard(codTrust: authMe.codTrust),
          ],
          if (hasCustomerRole) ...[
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          l10n.savedAddressesTitle,
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                        TextButton.icon(
                          key: const Key('profile_add_address_btn'),
                          onPressed: () => showAddressFormDialog(
                            context,
                            customerState: customerState,
                          ),
                          icon: const Icon(Icons.add),
                          label: Text(l10n.addAddressButton),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    if (customerState.addresses.isEmpty)
                      Text(l10n.noSavedAddresses)
                    else
                      for (final addr in customerState.addresses)
                        ListTile(
                          key: Key('profile_address_${addr.id}'),
                          contentPadding: EdgeInsets.zero,
                          title: Text(addr.label),
                          subtitle: Text(
                            addr.landmark != null && addr.landmark!.isNotEmpty
                                ? '${addr.streetAddress} • ${addr.landmark}'
                                : addr.streetAddress,
                          ),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              IconButton(
                                key: Key('profile_edit_address_${addr.id}'),
                                tooltip: l10n.editAddressButton,
                                icon: const Icon(Icons.edit_outlined, size: 20),
                                onPressed: () => showAddressFormDialog(
                                  context,
                                  customerState: customerState,
                                  existing: addr,
                                ),
                              ),
                              IconButton(
                                key: Key('profile_delete_address_${addr.id}'),
                                tooltip: l10n.deleteAddressButton,
                                icon:
                                    const Icon(Icons.delete_outline, size: 20),
                                onPressed: () => confirmDeleteAddress(
                                  context,
                                  customerState: customerState,
                                  address: addr,
                                ),
                              ),
                            ],
                          ),
                        ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
      ),
    );
  }
}

/// Plain-English (and Urdu) Help & Support dialog with FAQs and support contact details.
Future<void> showHelpSupportDialog(BuildContext context) async {
  final l10n = AppLocalizations.of(context);
  await showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('help_support_dialog'),
      title: Text(l10n.helpSupportTitle),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _FaqEntry(question: l10n.helpFaq1Q, answer: l10n.helpFaq1A),
            const SizedBox(height: 12),
            _FaqEntry(question: l10n.helpFaq2Q, answer: l10n.helpFaq2A),
            const SizedBox(height: 12),
            _FaqEntry(question: l10n.helpFaq3Q, answer: l10n.helpFaq3A),
            const Divider(height: 24),
            Text(
              l10n.helpSupportContactTitle,
              style: Theme.of(ctx).textTheme.titleSmall,
            ),
            const SizedBox(height: 4),
            Text(l10n.helpSupportContactBody),
          ],
        ),
      ),
      actions: [
        FilledButton(
          key: const Key('help_support_close_btn'),
          onPressed: () => Navigator.of(ctx).pop(),
          child: Text(l10n.commonClose),
        ),
      ],
    ),
  );
}

class _FaqEntry extends StatelessWidget {
  const _FaqEntry({required this.question, required this.answer});

  final String question;
  final String answer;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          question,
          style: Theme.of(context).textTheme.titleSmall,
        ),
        const SizedBox(height: 2),
        Text(answer),
      ],
    );
  }
}

class _CodTrustCard extends StatelessWidget {
  const _CodTrustCard({required this.codTrust});

  final CodTrustSummary codTrust;

  String _tierLabel(AppLocalizations l10n, String tier) {
    switch (tier) {
      case 'TRUSTED':
        return l10n.codTrustTierTrusted;
      case 'WATCHLIST':
        return l10n.codTrustTierWatchlist;
      case 'PICKUP_ONLY':
        return l10n.codTrustTierPickupOnly;
      case 'NEW':
      default:
        return l10n.codTrustTierNew;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final colorScheme = Theme.of(context).colorScheme;
    final Color badgeBg;
    final Color badgeFg;
    switch (codTrust.tier) {
      case 'TRUSTED':
        badgeBg = colorScheme.primaryContainer;
        badgeFg = colorScheme.onPrimaryContainer;
        break;
      case 'WATCHLIST':
        badgeBg = colorScheme.tertiaryContainer;
        badgeFg = colorScheme.onTertiaryContainer;
        break;
      case 'PICKUP_ONLY':
        badgeBg = colorScheme.errorContainer;
        badgeFg = colorScheme.onErrorContainer;
        break;
      case 'NEW':
      default:
        badgeBg = colorScheme.secondaryContainer;
        badgeFg = colorScheme.onSecondaryContainer;
        break;
    }

    return Card(
      key: const Key('profile_cod_trust_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Text(
                  l10n.codTrustCardTitle,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                Container(
                  key: const Key('profile_cod_trust_tier_badge'),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: badgeBg,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    _tierLabel(l10n, codTrust.tier),
                    style: Theme.of(context).textTheme.labelMedium?.copyWith(
                          color: badgeFg,
                          fontWeight: FontWeight.w600,
                        ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            _TrustMetricRow(
              label: l10n.codTrustCompletedOrdersLabel,
              value: '${codTrust.completedOrders}',
            ),
            const SizedBox(height: 6),
            _TrustMetricRow(
              label: l10n.codTrustStrikesLabel,
              value: '${codTrust.verifiedRefusals30d} / 3',
            ),
            const SizedBox(height: 6),
            _TrustMetricRow(
              label: l10n.codTrustLimitLabel,
              value: formatPkr(codTrust.maxCodPkr),
              bold: true,
            ),
          ],
        ),
      ),
    );
  }
}

class _TrustMetricRow extends StatelessWidget {
  const _TrustMetricRow({
    required this.label,
    required this.value,
    this.bold = false,
  });

  final String label;
  final String value;
  final bool bold;

  @override
  Widget build(BuildContext context) {
    final valueStyle = bold
        ? Theme.of(context)
            .textTheme
            .bodyMedium
            ?.copyWith(fontWeight: FontWeight.bold)
        : Theme.of(context).textTheme.bodyMedium;
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(
          label,
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                color: Theme.of(context).colorScheme.onSurfaceVariant,
              ),
        ),
        Text(value, style: valueStyle),
      ],
    );
  }
}
