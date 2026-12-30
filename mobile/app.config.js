// The Maps key is provided by the native build environment (EAS or local).
// Restrict the key to the Android package and signing certificate in Google Cloud.
module.exports = ({ config }) => {
  const apiKey = process.env.GOOGLE_MAPS_ANDROID_API_KEY;
  return apiKey ? {
    ...config,
    plugins: [...(config.plugins ?? []), ['react-native-maps', { androidGoogleMapsApiKey: apiKey }]],
  } : config;
};
