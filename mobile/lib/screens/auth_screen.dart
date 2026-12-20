import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../state/app_state.dart';
import '../widgets/brand_background.dart';
import '../widgets/produce_image.dart';

enum _AuthViewMode { signIn, signUp, resetPassword }

/// Email/password Sign In (with remembered email), Sign Up, Password Reset, and Guest entry.
class AuthScreen extends StatefulWidget {
  const AuthScreen({super.key});

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  final _formKey = GlobalKey<FormState>();
  final _emailController = TextEditingController();
  final _passwordController = TextEditingController();
  final _fullNameController = TextEditingController();

  _AuthViewMode _viewMode = _AuthViewMode.signIn;
  String? _infoMessage;
  bool _prefilledEmail = false;
  bool _obscurePassword = true;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_prefilledEmail) {
      final remembered = context.read<AppState>().rememberedEmail;
      if (remembered != null &&
          remembered.isNotEmpty &&
          _emailController.text.isEmpty) {
        _emailController.text = remembered;
      }
      _prefilledEmail = true;
    }
  }

  @override
  void dispose() {
    _emailController.dispose();
    _passwordController.dispose();
    _fullNameController.dispose();
    super.dispose();
  }

  void _switchView(_AuthViewMode next) {
    context.read<AppState>().clearError();
    setState(() {
      _viewMode = next;
      _infoMessage = null;
    });
  }

  Future<void> _submit() async {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    final appState = context.read<AppState>();
    final l10n = AppLocalizations.of(context);
    setState(() => _infoMessage = null);

    switch (_viewMode) {
      case _AuthViewMode.signIn:
        await appState.signIn(
          email: _emailController.text,
          password: _passwordController.text,
        );
        break;
      case _AuthViewMode.signUp:
        final signedIn = await appState.signUp(
          email: _emailController.text,
          password: _passwordController.text,
          fullName: _fullNameController.text,
        );
        if (!signedIn && appState.errorMessage == null && mounted) {
          setState(() {
            _infoMessage = l10n.signUpSuccess;
            _viewMode = _AuthViewMode.signIn;
          });
        }
        break;
      case _AuthViewMode.resetPassword:
        final ok = await appState.resetPassword(_emailController.text);
        if (ok && mounted) {
          setState(() => _infoMessage = l10n.resetLinkSent);
        }
        break;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final appState = context.watch<AppState>();

    final String title;
    switch (_viewMode) {
      case _AuthViewMode.signIn:
        title = l10n.signIn;
        break;
      case _AuthViewMode.signUp:
        title = l10n.signUp;
        break;
      case _AuthViewMode.resetPassword:
        title = l10n.resetPassword;
        break;
    }

    final isDark = Theme.of(context).brightness == Brightness.dark;
    final cardBg = isDark
        ? const Color(0xFF1E293B).withValues(alpha: 0.92)
        : Colors.white.withValues(alpha: 0.94);
    final cardBorder =
        isDark ? const Color(0xFF334155) : const Color(0xFFDCECDD);

    return Scaffold(
      body: BrandBackground(
        subtle: false,
        child: SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                // Top-right language toggle pill
                Align(
                  alignment: AlignmentDirectional.centerEnd,
                  child: TextButton(
                    key: const Key('auth_lang_toggle'),
                    style: TextButton.styleFrom(
                      foregroundColor:
                          isDark ? Colors.white : const Color(0xFF1B5E20),
                      backgroundColor: isDark
                          ? const Color(0xFF1E293B).withValues(alpha: 0.85)
                          : Colors.white.withValues(alpha: 0.9),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 6,
                      ),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(18),
                        side: BorderSide(color: cardBorder),
                      ),
                    ),
                    onPressed: () {
                      final nextLocale = appState.locale.languageCode == 'en'
                          ? const Locale('ur')
                          : const Locale('en');
                      appState.setLocale(nextLocale);
                    },
                    child: Text(
                      appState.locale.languageCode == 'en'
                          ? l10n.urduLabel
                          : l10n.englishLabel,
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                  ),
                ),
                const SizedBox(height: 8),

                // Centered Sabzi Wala logo + brand title over negative space
                Center(
                  child: Column(
                    children: [
                      Container(
                        padding: const EdgeInsets.all(6),
                        decoration: BoxDecoration(
                          color: isDark
                              ? const Color(0xFF1E293B).withValues(alpha: 0.92)
                              : Colors.white.withValues(alpha: 0.95),
                          borderRadius: BorderRadius.circular(20),
                          boxShadow: [
                            BoxShadow(
                              color: Colors.black.withValues(
                                alpha: isDark ? 0.4 : 0.16,
                              ),
                              blurRadius: 14,
                              offset: const Offset(0, 4),
                            ),
                          ],
                        ),
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(14),
                          child: Image.asset(
                            kLogoAssetPath,
                            key: const Key('auth_logo_image'),
                            width: 72,
                            height: 72,
                            fit: BoxFit.cover,
                            errorBuilder: (_, _, _) => Container(
                              width: 72,
                              height: 72,
                              color: const Color(0xFFE8F5E9),
                              alignment: Alignment.center,
                              child: const Icon(
                                Icons.eco_rounded,
                                size: 38,
                                color: Color(0xFF1B5E20),
                              ),
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 10),
                      Container(
                        padding: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 8,
                        ),
                        decoration: BoxDecoration(
                          color: cardBg,
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(color: cardBorder),
                        ),
                        child: Column(
                          children: [
                            Text(
                              l10n.appTitle,
                              style: Theme.of(context)
                                  .textTheme
                                  .titleLarge
                                  ?.copyWith(
                                    color:
                                        Theme.of(context).colorScheme.primary,
                                    fontWeight: FontWeight.bold,
                                  ),
                            ),
                            const SizedBox(height: 2),
                            Text(
                              l10n.appTagline,
                              key: const Key('auth_tagline_text'),
                              style: Theme.of(context)
                                  .textTheme
                                  .bodySmall
                                  ?.copyWith(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .onSurfaceVariant,
                                  ),
                              textAlign: TextAlign.center,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),

                // Clean readable form card over the background
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 420),
                    child: Card(
                      color: cardBg,
                      elevation: 3,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(18),
                        side: BorderSide(
                          color: cardBorder,
                          width: 1,
                        ),
                      ),
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Form(
                          key: _formKey,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text(
                                title,
                                style: Theme.of(context)
                                    .textTheme
                                    .titleLarge
                                    ?.copyWith(
                                      fontWeight: FontWeight.bold,
                                      color:
                                          Theme.of(context).colorScheme.primary,
                                    ),
                                textAlign: TextAlign.center,
                              ),
                              const SizedBox(height: 12),
                              if (_infoMessage != null) ...[
                                MaterialBanner(
                                  content: Text(_infoMessage!),
                                  actions: const [SizedBox.shrink()],
                                ),
                                const SizedBox(height: 10),
                              ],
                              if (appState.errorMessage != null) ...[
                                Container(
                                  padding: const EdgeInsets.all(10),
                                  decoration: BoxDecoration(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .errorContainer,
                                    borderRadius: BorderRadius.circular(10),
                                  ),
                                  child: Text(
                                    appState.errorMessage!,
                                    style: TextStyle(
                                      color: Theme.of(context)
                                          .colorScheme
                                          .onErrorContainer,
                                    ),
                                  ),
                                ),
                                const SizedBox(height: 10),
                              ],
                              if (_viewMode == _AuthViewMode.signUp) ...[
                                TextFormField(
                                  key: const Key('full_name_field'),
                                  controller: _fullNameController,
                                  decoration: InputDecoration(
                                    labelText: l10n.fullNameLabel,
                                    prefixIcon: const Icon(
                                      Icons.person_outline,
                                    ),
                                    isDense: true,
                                  ),
                                  textInputAction: TextInputAction.next,
                                  validator: (value) {
                                    if (value == null || value.trim().isEmpty) {
                                      return l10n.fullNameRequired;
                                    }
                                    return null;
                                  },
                                ),
                                const SizedBox(height: 10),
                              ],
                              TextFormField(
                                key: const Key('email_field'),
                                controller: _emailController,
                                decoration: InputDecoration(
                                  labelText: l10n.emailLabel,
                                  prefixIcon: const Icon(Icons.email_outlined),
                                  isDense: true,
                                ),
                                keyboardType: TextInputType.emailAddress,
                                textInputAction:
                                    _viewMode == _AuthViewMode.resetPassword
                                        ? TextInputAction.done
                                        : TextInputAction.next,
                                validator: (value) {
                                  if (value == null || !value.contains('@')) {
                                    return l10n.emailRequired;
                                  }
                                  return null;
                                },
                              ),
                              if (_viewMode != _AuthViewMode.resetPassword) ...[
                                const SizedBox(height: 10),
                                TextFormField(
                                  key: const Key('password_field'),
                                  controller: _passwordController,
                                  decoration: InputDecoration(
                                    labelText: l10n.passwordLabel,
                                    prefixIcon: const Icon(Icons.lock_outline),
                                    isDense: true,
                                    suffixIcon: IconButton(
                                      key: const Key(
                                        'password_visibility_toggle',
                                      ),
                                      tooltip: _obscurePassword
                                          ? l10n.showPasswordTooltip
                                          : l10n.hidePasswordTooltip,
                                      icon: Icon(
                                        _obscurePassword
                                            ? Icons.visibility_outlined
                                            : Icons.visibility_off_outlined,
                                      ),
                                      onPressed: () {
                                        setState(() {
                                          _obscurePassword = !_obscurePassword;
                                        });
                                      },
                                    ),
                                  ),
                                  obscureText: _obscurePassword,
                                  textInputAction: TextInputAction.done,
                                  validator: (value) {
                                    if (value == null || value.length < 6) {
                                      return l10n.passwordTooShort;
                                    }
                                    return null;
                                  },
                                ),
                              ],
                              const SizedBox(height: 14),
                              FilledButton(
                                key: const Key('auth_submit_button'),
                                onPressed: appState.isBusy ? null : _submit,
                                child: appState.isBusy
                                    ? const SizedBox(
                                        height: 20,
                                        width: 20,
                                        child: CircularProgressIndicator(
                                          strokeWidth: 2,
                                          color: Colors.white,
                                        ),
                                      )
                                    : Text(
                                        _viewMode == _AuthViewMode.resetPassword
                                            ? l10n.sendResetLink
                                            : title,
                                      ),
                              ),
                              const SizedBox(height: 4),
                              if (_viewMode == _AuthViewMode.signIn) ...[
                                TextButton(
                                  key: const Key('forgot_password_button'),
                                  style: TextButton.styleFrom(
                                    visualDensity: VisualDensity.compact,
                                  ),
                                  onPressed: () =>
                                      _switchView(_AuthViewMode.resetPassword),
                                  child: Text(l10n.forgotPassword),
                                ),
                                TextButton(
                                  key: const Key('switch_to_signup_button'),
                                  style: TextButton.styleFrom(
                                    visualDensity: VisualDensity.compact,
                                  ),
                                  onPressed: () =>
                                      _switchView(_AuthViewMode.signUp),
                                  child: Text(l10n.needAccount),
                                ),
                              ] else if (_viewMode == _AuthViewMode.signUp) ...[
                                TextButton(
                                  key: const Key('switch_to_signin_button'),
                                  style: TextButton.styleFrom(
                                    visualDensity: VisualDensity.compact,
                                  ),
                                  onPressed: () =>
                                      _switchView(_AuthViewMode.signIn),
                                  child: Text(l10n.haveAccount),
                                ),
                              ] else ...[
                                TextButton(
                                  key: const Key('back_to_signin_button'),
                                  style: TextButton.styleFrom(
                                    visualDensity: VisualDensity.compact,
                                  ),
                                  onPressed: () =>
                                      _switchView(_AuthViewMode.signIn),
                                  child: Text(l10n.backToSignIn),
                                ),
                              ],
                              const Divider(height: 16),
                              OutlinedButton(
                                key: const Key('continue_as_guest_button'),
                                onPressed: appState.isBusy
                                    ? null
                                    : () => appState.continueAsGuest(),
                                child: Text(l10n.continueAsGuest),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
