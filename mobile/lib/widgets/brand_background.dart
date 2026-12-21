import 'dart:ui';

import 'package:flutter/material.dart';

import 'produce_image.dart';

/// App-wide theme-aware background wrapper using `bg_light.jpeg` in Light Mode
/// and `bg_dark.jpeg` in Dark Mode.
///
/// - `subtle: false` renders the crisp full-bleed artwork (used on Login/Signup
///   and Splash screens).
/// - `subtle: true` applies a gentle blur (`BackdropFilter`) and a translucent
///   surface tint (`~58%` light / `~62%` dark) so inner screens show tasteful
///   brand artwork while keeping cards and text readable.
class BrandBackground extends StatelessWidget {
  const BrandBackground({
    super.key,
    required this.child,
    this.subtle = true,
    this.overlayOpacity,
    this.blurSigma = 1.8,
  });

  final Widget child;
  final bool subtle;
  final double? overlayOpacity;
  final double blurSigma;

  @override
  Widget build(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final assetPath = isDark ? kBgDarkAssetPath : kBgLightAssetPath;
    final fallbackColor =
        isDark ? const Color(0xFF0F172A) : const Color(0xFFF5FAF5);
    final effectiveOpacity = overlayOpacity ?? (isDark ? 0.62 : 0.58);

    return Stack(
      fit: StackFit.expand,
      children: [
        Positioned.fill(
          child: Image.asset(
            assetPath,
            key: Key(
              subtle ? 'brand_bg_subtle_image' : 'brand_bg_crisp_image',
            ),
            fit: BoxFit.cover,
            errorBuilder: (_, _, _) => ColoredBox(color: fallbackColor),
          ),
        ),
        if (subtle)
          Positioned.fill(
            child: ClipRect(
              child: BackdropFilter(
                filter: ImageFilter.blur(sigmaX: blurSigma, sigmaY: blurSigma),
                child: ColoredBox(
                  color: fallbackColor.withValues(alpha: effectiveOpacity),
                ),
              ),
            ),
          ),
        child,
      ],
    );
  }
}
