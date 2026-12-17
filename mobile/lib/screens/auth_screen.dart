import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../l10n/app_localizations.dart';
import '../state/app_state.dart';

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

    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.appTitle),
        actions: [
          TextButton(
            key: const Key('auth_lang_toggle'),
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
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: Form(
                key: _formKey,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(
                      title,
                      style: Theme.of(context).textTheme.headlineSmall,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 20),
                    if (_infoMessage != null) ...[
                      MaterialBanner(
                        content: Text(_infoMessage!),
                        actions: const [SizedBox.shrink()],
                      ),
                      const SizedBox(height: 12),
                    ],
                    if (appState.errorMessage != null) ...[
                      Container(
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: Theme.of(context).colorScheme.errorContainer,
                          borderRadius: BorderRadius.circular(8),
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
                      const SizedBox(height: 12),
                    ],
                    if (_viewMode == _AuthViewMode.signUp) ...[
                      TextFormField(
                        key: const Key('full_name_field'),
                        controller: _fullNameController,
                        decoration: InputDecoration(
                          labelText: l10n.fullNameLabel,
                          border: const OutlineInputBorder(),
                        ),
                        textInputAction: TextInputAction.next,
                        validator: (value) {
                          if (value == null || value.trim().isEmpty) {
                            return l10n.fullNameRequired;
                          }
                          return null;
                        },
                      ),
                      const SizedBox(height: 12),
                    ],
                    TextFormField(
                      key: const Key('email_field'),
                      controller: _emailController,
                      decoration: InputDecoration(
                        labelText: l10n.emailLabel,
                        border: const OutlineInputBorder(),
                      ),
                      keyboardType: TextInputType.emailAddress,
                      textInputAction: _viewMode == _AuthViewMode.resetPassword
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
                      const SizedBox(height: 12),
                      TextFormField(
                        key: const Key('password_field'),
                        controller: _passwordController,
                        decoration: InputDecoration(
                          labelText: l10n.passwordLabel,
                          border: const OutlineInputBorder(),
                        ),
                        obscureText: true,
                        textInputAction: TextInputAction.done,
                        validator: (value) {
                          if (value == null || value.length < 6) {
                            return l10n.passwordTooShort;
                          }
                          return null;
                        },
                      ),
                    ],
                    const SizedBox(height: 20),
                    FilledButton(
                      key: const Key('auth_submit_button'),
                      onPressed: appState.isBusy ? null : _submit,
                      child: appState.isBusy
                          ? const SizedBox(
                              height: 20,
                              width: 20,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : Text(
                              _viewMode == _AuthViewMode.resetPassword
                                  ? l10n.sendResetLink
                                  : title,
                            ),
                    ),
                    const SizedBox(height: 8),
                    if (_viewMode == _AuthViewMode.signIn) ...[
                      TextButton(
                        key: const Key('forgot_password_button'),
                        onPressed: () =>
                            _switchView(_AuthViewMode.resetPassword),
                        child: Text(l10n.forgotPassword),
                      ),
                      TextButton(
                        key: const Key('switch_to_signup_button'),
                        onPressed: () => _switchView(_AuthViewMode.signUp),
                        child: Text(l10n.needAccount),
                      ),
                    ] else if (_viewMode == _AuthViewMode.signUp) ...[
                      TextButton(
                        key: const Key('switch_to_signin_button'),
                        onPressed: () => _switchView(_AuthViewMode.signIn),
                        child: Text(l10n.haveAccount),
                      ),
                    ] else ...[
                      TextButton(
                        key: const Key('back_to_signin_button'),
                        onPressed: () => _switchView(_AuthViewMode.signIn),
                        child: Text(l10n.backToSignIn),
                      ),
                    ],
                    const Divider(height: 28),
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
    );
  }
}
