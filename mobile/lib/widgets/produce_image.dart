import 'package:flutter/material.dart';

/// Bundled branding & uniform studio-style produce asset paths.
const String kLogoAssetPath = 'assets/images/logo.jpeg';
const String kBgLightAssetPath = 'assets/images/bg_light.jpeg';
const String kBgDarkAssetPath = 'assets/images/bg_dark.jpeg';
const String kDefaultProduceAssetPath = 'assets/images/veg_default.jpg';

/// Resolves an English and/or Urdu produce title to one of the bundled uniform
/// studio-style thumbnails, defaulting to `assets/images/veg_default.jpg`.
String resolveProduceAssetPath({String? titleEn, String? titleUr}) {
  final combined = '${titleEn ?? ''} ${titleUr ?? ''}'.toLowerCase();

  if (combined.contains('potato') ||
      combined.contains('aloo') ||
      combined.contains('آلو')) {
    return 'assets/images/veg_potato.jpg';
  }
  if (combined.contains('onion') ||
      combined.contains('pyaz') ||
      combined.contains('پیاز')) {
    return 'assets/images/veg_onion.jpg';
  }
  if (combined.contains('tomato') ||
      combined.contains('tamatar') ||
      combined.contains('ٹماٹر')) {
    return 'assets/images/veg_tomato.jpg';
  }
  if (combined.contains('spinach') ||
      combined.contains('palak') ||
      combined.contains('پالک')) {
    return 'assets/images/veg_spinach.jpg';
  }
  if (combined.contains('carrot') ||
      combined.contains('gajar') ||
      combined.contains('گاجر')) {
    return 'assets/images/veg_carrot.jpg';
  }
  if (combined.contains('okra') ||
      combined.contains('bhindi') ||
      combined.contains('بھنڈی')) {
    return 'assets/images/veg_okra.jpg';
  }
  if (combined.contains('cabbage') ||
      combined.contains('gobhi') ||
      combined.contains('گوبھی')) {
    return 'assets/images/veg_cabbage.jpg';
  }
  return kDefaultProduceAssetPath;
}

/// Uniform rounded produce thumbnail that prefers a valid HTTP(S) [imageUrl]
/// and falls back cleanly to a keyword-matched local bundled asset (and an
/// icon placeholder if asset decoding fails in tests).
class ProduceImage extends StatelessWidget {
  const ProduceImage({
    super.key,
    this.size = 56,
    this.titleEn,
    this.titleUr,
    this.imageUrl,
    this.borderRadius = 12,
  });

  final double size;
  final String? titleEn;
  final String? titleUr;
  final String? imageUrl;
  final double borderRadius;

  bool get _hasNetworkUrl {
    final trimmed = imageUrl?.trim().toLowerCase() ?? '';
    return trimmed.startsWith('http://') || trimmed.startsWith('https://');
  }

  Widget _buildFallbackIcon() {
    return Container(
      width: size,
      height: size,
      color: const Color(0xFFE8F5E9),
      alignment: Alignment.center,
      child: Icon(
        Icons.eco_rounded,
        size: size * 0.5,
        color: const Color(0xFF2E7D32),
      ),
    );
  }

  int _decodeDimension(BuildContext context) {
    final dpr = MediaQuery.devicePixelRatioOf(context);
    return (size * dpr).round().clamp(64, 512);
  }

  Widget _fadeFrameBuilder(
    BuildContext context,
    Widget child,
    int? frame,
    bool wasSynchronouslyLoaded,
  ) {
    if (wasSynchronouslyLoaded) return child;
    return AnimatedOpacity(
      opacity: frame == null ? 0.0 : 1.0,
      duration: const Duration(milliseconds: 220),
      curve: Curves.easeOut,
      child: child,
    );
  }

  Widget _buildLocalAsset(String assetPath) {
    return Image.asset(
      assetPath,
      width: size,
      height: size,
      fit: BoxFit.cover,
      frameBuilder: _fadeFrameBuilder,
      errorBuilder: (_, _, _) => _buildFallbackIcon(),
    );
  }

  @override
  Widget build(BuildContext context) {
    final assetPath = resolveProduceAssetPath(
      titleEn: titleEn,
      titleUr: titleUr,
    );
    final decodeDim = _decodeDimension(context);

    final Widget imageWidget = _hasNetworkUrl
        ? Image.network(
            imageUrl!.trim(),
            width: size,
            height: size,
            cacheWidth: decodeDim,
            cacheHeight: decodeDim,
            fit: BoxFit.cover,
            frameBuilder: _fadeFrameBuilder,
            errorBuilder: (_, _, _) => _buildLocalAsset(assetPath),
          )
        : _buildLocalAsset(assetPath);

    final isDark = Theme.of(context).brightness == Brightness.dark;
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: isDark ? const Color(0xFF1E293B) : const Color(0xFFF5FAF5),
        borderRadius: BorderRadius.circular(borderRadius),
        border: Border.all(
          color: isDark ? const Color(0xFF334155) : const Color(0xFFDCECDD),
          width: 1,
        ),
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(
          borderRadius > 1 ? borderRadius - 1 : 0,
        ),
        child: imageWidget,
      ),
    );
  }
}

/// Rounded shop photo or emerald-green storefront badge for Discovery & Shop headers.
class ShopBadge extends StatelessWidget {
  const ShopBadge({
    super.key,
    this.size = 48,
    this.borderRadius = 12,
    this.imageUrl,
  });

  final double size;
  final double borderRadius;
  final String? imageUrl;

  bool get _hasNetworkUrl {
    final trimmed = imageUrl?.trim().toLowerCase() ?? '';
    return trimmed.startsWith('http://') || trimmed.startsWith('https://');
  }

  Widget _buildDefaultBadge() {
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [
            Color(0xFF1B5E20),
            Color(0xFF2E7D32),
          ],
        ),
        borderRadius: BorderRadius.circular(borderRadius),
        boxShadow: const [
          BoxShadow(
            color: Color(0x1F1B5E20),
            blurRadius: 6,
            offset: Offset(0, 2),
          ),
        ],
      ),
      alignment: Alignment.center,
      child: Icon(
        Icons.storefront_rounded,
        color: Colors.white,
        size: size * 0.54,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (!_hasNetworkUrl) {
      return _buildDefaultBadge();
    }
    final dpr = MediaQuery.devicePixelRatioOf(context);
    final decodeDim = (size * dpr).round().clamp(64, 512);
    return ClipRRect(
      borderRadius: BorderRadius.circular(borderRadius),
      child: Image.network(
        imageUrl!.trim(),
        width: size,
        height: size,
        cacheWidth: decodeDim,
        cacheHeight: decodeDim,
        fit: BoxFit.cover,
        frameBuilder: (context, child, frame, wasSynchronouslyLoaded) {
          if (wasSynchronouslyLoaded) return child;
          return AnimatedOpacity(
            opacity: frame == null ? 0.0 : 1.0,
            duration: const Duration(milliseconds: 220),
            curve: Curves.easeOut,
            child: child,
          );
        },
        errorBuilder: (_, _, _) => _buildDefaultBadge(),
      ),
    );
  }
}
