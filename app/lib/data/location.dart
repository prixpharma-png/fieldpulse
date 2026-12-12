import 'package:geolocator/geolocator.dart';

class Fix {
  Fix(this.lat, this.lng, this.accuracy, this.mocked);
  final double lat, lng, accuracy;
  final bool mocked;
}

/// Current GPS position. Works offline (GPS needs no internet).
Future<Fix> currentFix() async {
  if (!await Geolocator.isLocationServiceEnabled()) {
    throw Exception('Turn on Location (GPS) and try again.');
  }
  var perm = await Geolocator.checkPermission();
  if (perm == LocationPermission.denied) perm = await Geolocator.requestPermission();
  if (perm == LocationPermission.denied || perm == LocationPermission.deniedForever) {
    throw Exception('Location permission is needed to mark attendance and visits.');
  }
  final p = await Geolocator.getCurrentPosition(
      locationSettings: const LocationSettings(accuracy: LocationAccuracy.high, timeLimit: Duration(seconds: 30)));
  return Fix(p.latitude, p.longitude, p.accuracy, p.isMocked);
}
