import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'l10n/app_localizations.dart';
import 'screens/auth_screen.dart';
import 'screens/home_shell.dart';
import 'state/app_state.dart';
import 'state/customer_state.dart';
import 'state/seller_state.dart';

/// Root `MaterialApp` configured with EN/UR localization and automatic RTL.
class SabziWalaApp extends StatefulWidget {
  const SabziWalaApp({
    super.key,
    required this.appState,
    this.customerState,
    this.sellerState,
  });

  final AppState appState;
  final CustomerState? customerState;
  final SellerState? sellerState;

  @override
  State<SabziWalaApp> createState() => _SabziWalaAppState();
}

class _SabziWalaAppState extends State<SabziWalaApp> {
  late final CustomerState _customerState;
  late final bool _ownsCustomerState;
  late final SellerState _sellerState;
  late final bool _ownsSellerState;

  @override
  void initState() {
    super.initState();
    if (widget.customerState != null) {
      _customerState = widget.customerState!;
      _ownsCustomerState = false;
    } else {
      _customerState = CustomerState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsCustomerState = true;
    }
    if (widget.sellerState != null) {
      _sellerState = widget.sellerState!;
      _ownsSellerState = false;
    } else {
      _sellerState = SellerState(
        apiClient: widget.appState.apiClient,
        isAuthenticated: widget.appState.isAuthenticated,
      );
      _ownsSellerState = true;
    }
    _syncAuthHooks();
  }

  void _syncAuthHooks() {
    final authed =
        widget.appState.isAuthenticated && !widget.appState.isLockedOut;
    _customerState.setAuthenticated(authed);
    _sellerState.setAuthenticated(authed);
    widget.appState.onSignedIn = () async {
      _customerState.setAuthenticated(true);
      _sellerState.setAuthenticated(true);
      await _customerState.mergeGuestCartOnSignIn();
    };
    widget.appState.onSignedOut = () {
      _customerState.setAuthenticated(false);
      _sellerState.setAuthenticated(false);
    };
  }

  @override
  void dispose() {
    if (_ownsCustomerState) {
      _customerState.dispose();
    }
    if (_ownsSellerState) {
      _sellerState.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        ChangeNotifierProvider<AppState>.value(value: widget.appState),
        ChangeNotifierProvider<CustomerState>.value(value: _customerState),
        ChangeNotifierProvider<SellerState>.value(value: _sellerState),
      ],
      child: Consumer<AppState>(
        builder: (context, state, _) {
          return MaterialApp(
            onGenerateTitle: (context) => AppLocalizations.of(context).appTitle,
            debugShowCheckedModeBanner: false,
            locale: state.locale,
            supportedLocales: const [
              Locale('en'),
              Locale('ur'),
            ],
            localizationsDelegates: const [
              AppLocalizations.delegate,
              GlobalMaterialLocalizations.delegate,
              GlobalWidgetsLocalizations.delegate,
              GlobalCupertinoLocalizations.delegate,
            ],
            theme: ThemeData(
              colorScheme: ColorScheme.fromSeed(seedColor: Colors.green),
              useMaterial3: true,
            ),
            home: _buildHome(state),
          );
        },
      ),
    );
  }

  Widget _buildHome(AppState state) {
    if (state.isBootstrapping) {
      return const _BootstrapLoadingScreen();
    }
    if (state.isLockedOut || state.isAuthenticated || !state.showAuthScreen) {
      return const HomeShell();
    }
    return const AuthScreen();
  }
}

class _BootstrapLoadingScreen extends StatelessWidget {
  const _BootstrapLoadingScreen();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Scaffold(
      body: Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const CircularProgressIndicator(),
            const SizedBox(height: 16),
            Text(l10n.loadingSession),
          ],
        ),
      ),
    );
  }
}
