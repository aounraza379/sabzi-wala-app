import 'package:flutter/services.dart';

const String kInvalidPkPhoneMessage =
    'Enter a valid Pakistan mobile number (e.g. 03001234567)';

final RegExp _pkPhonePattern = RegExp(r'^(\+923|03)[0-9]{9}$');

/// Input formatters restricting phone fields to digits and '+' with max 13 chars
/// (`+923XXXXXXXXX` is 13 chars; `03XXXXXXXXX` is 11 chars).
List<TextInputFormatter> get pkPhoneInputFormatters => <TextInputFormatter>[
      FilteringTextInputFormatter.allow(RegExp(r'[0-9+]')),
      LengthLimitingTextInputFormatter(13),
    ];

/// Returns true if [raw] matches a valid Pakistan mobile number
/// (`03XXXXXXXXX` or `+923XXXXXXXXX`).
bool isValidPkPhone(String raw) {
  final cleaned = raw.trim().replaceAll(RegExp(r'[\s\-()]+'), '');
  return _pkPhonePattern.hasMatch(cleaned);
}

/// Form field validator for Pakistan mobile numbers.
String? validatePkPhone(
  String? value, {
  String? errorMessage,
  bool allowEmpty = false,
}) {
  final trimmed = value?.trim() ?? '';
  if (trimmed.isEmpty) {
    return allowEmpty ? null : (errorMessage ?? kInvalidPkPhoneMessage);
  }
  if (!isValidPkPhone(trimmed)) {
    return errorMessage ?? kInvalidPkPhoneMessage;
  }
  return null;
}
