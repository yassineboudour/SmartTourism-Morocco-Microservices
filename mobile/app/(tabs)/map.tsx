import { useLocale } from '../../src/ui/Locale';
import * as Location from 'expo-location';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { memo, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ActivityIndicator, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View, useWindowDimensions, type LayoutChangeEvent } from 'react-native';
import MapView, { Marker } from 'react-native-maps';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../src/services/api';
import { mapPoint, placeId } from '../../src/services/catalogue';
import { placeHref } from '../../src/services/discovery';
import { locate, markerLimit, morocco, scheduleMarkers, settleRegion, viewport, type MapSize, type Point, type Region } from '../../src/services/geo';
import { groupMarkers } from '../../src/services/mapClusters';
import { useRequest } from '../../src/services/useRequest';
import type { MapPlace } from '../../src/types/api';
import { formatDistance } from '../../src/services/language';
import { useColors, themed } from '../../src/ui/theme';

type MarkerPlace = MapPlace & { distance_km?: number };
type Search = { category: string } | { point: Point | undefined; radius: number };
type Results = { status: 'loading' | 'error' | 'loaded'; places: MarkerPlace[]; search?: Search };
const noPlaces: MarkerPlace[] = [];
const noCategories: string[] = [];
const radii = [5, 15, 30];

const Filters = memo(function Filters({ categories, category, nearby, radius, onCategory, onRadius }:
  { categories: string[]; category: string; nearby: boolean; radius: number;
    onCategory: (value: string) => void; onRadius: (value: number) => void }) {
  const styles = useStyles();
  const { t } = useLocale();
  return <ScrollView horizontal style={styles.filters} contentContainerStyle={styles.row} showsHorizontalScrollIndicator={false}>
    {nearby ? radii.map(value => <Action key={value} active={radius === value}
      onPress={() => onRadius(value)}>{value} {t('kmUnit')}</Action>) :
      ['', ...categories].map(value => <Action key={value} active={category === value}
        onPress={() => onCategory(value)}>{value ? t(value) : t('allCategories')}</Action>)}
  </ScrollView>;
});

const ZoomControls = memo(function ZoomControls({ zoom }: { zoom: (factor: number) => void }) {
  const { t } = useLocale();
  return <>
    <Action label={t('zoomInMap')} onPress={() => zoom(0.55)}>+</Action>
    <Action label={t('zoomOutMap')} onPress={() => zoom(1.8)}>−</Action>
  </>;
});

function Action({ children, onPress, active = false, label, disabled = false }:
  { children: ReactNode; onPress: () => void; active?: boolean; label?: string; disabled?: boolean }) {
  const styles = useStyles();
  return <Pressable accessibilityRole="button" accessibilityLabel={label}
    accessibilityState={{ disabled, selected: active }} disabled={disabled} onPress={onPress}
    style={[styles.button, active && styles.active, disabled && styles.disabled]}>
    <Text style={[styles.buttonText, active && styles.activeText]}>{children}</Text>
  </Pressable>;
}

export default function MapScreen() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const router = useRouter();
  const { placeId: target } = useLocalSearchParams<{ placeId?: string }>();
  const map = useRef<MapView>(null);
  const [region, setRegion] = useState(morocco);
  const initialRegion = useRef(morocco);
  const cameraRegion = useRef(morocco);
  const [mapSize, setMapSize] = useState<MapSize>({ width: 0, height: 0 });
  const layoutSize = useRef(mapSize);
  const [category, setCategory] = useState('');
  const [mapQuery, setMapQuery] = useState('');
  const [mapQueryError, setMapQueryError] = useState('');
  const mapSearchRequest = useRef<AbortController | null>(null);
  const [results, setResults] = useState<Results>({ status: 'loading', places: noPlaces });
  const [selection, setSelection] = useState<MarkerPlace>();
  const [openCluster, setOpenCluster] = useState<string>();
  const [focus, setFocus] = useState<MarkerPlace>();
  const [radius, setRadius] = useState(5);
  const [nearby, setNearby] = useState(false);
  const [position, setPosition] = useState<Point>();
  const [gps, setGps] = useState('');
  const [locating, setLocating] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [mapAttempt, setMapAttempt] = useState(0);
  const [ready, setReady] = useState(false);
  const [mapFailed, setMapFailed] = useState(false);
  const [tilesLoaded, setTilesLoaded] = useState(Platform.OS === 'ios');
  const [detailAttempt, setDetailAttempt] = useState(0);
  const [detailError, setDetailError] = useState(false);
  const { height } = useWindowDimensions();
  const filters = useRequest(api.catalogueFilters);
  const displayBounds = useMemo(() => viewport(region), [region]);
  const searchBounds = nearby ? null : displayBounds;
  const activeCategory = nearby ? '' : category;
  const nearbyPoint = nearby ? position : undefined;
  const nearbyRadius = nearby ? radius : 0;
  const search = useMemo<Search>(() => nearby ? { point: nearbyPoint, radius: nearbyRadius } :
    { category: activeCategory }, [nearby, nearbyPoint, nearbyRadius, activeCategory]);
  const filterCategories = filters.state.status === 'loaded' ? filters.state.data.categories : noCategories;
  const recenter = useCallback((point: Point, delta = 0.09) => {
    map.current?.animateToRegion({ ...point, latitudeDelta: delta, longitudeDelta: delta }, 450);
  }, []);
  useEffect(() => () => mapSearchRequest.current?.abort(), []);
  async function findPlace() {
    mapSearchRequest.current?.abort();
    const request = new AbortController(); mapSearchRequest.current = request;
    setMapQueryError('');
    try {
      const page = await api.places(request.signal, { q: mapQuery.trim(), limit: 5 });
      if (request.signal.aborted) return;
      const place = page.items.find(item => mapPoint(item.latitude, item.longitude));
      if (!place) { setMapQueryError('noPlace'); return; }
      const point = mapPoint(place.latitude, place.longitude);
      if (!point) return;
      setNearby(false); setCategory(''); setFocus({ ...place, ...point }); setSelection({ ...place, ...point });
      recenter(point);
    } catch { if (!request.signal.aborted) setMapQueryError('noSearch'); }
  }

  const onMapLayout = useCallback(({ nativeEvent: { layout: { width, height } } }: LayoutChangeEvent) => {
    if (width === layoutSize.current.width && height === layoutSize.current.height) return;
    layoutSize.current = { width, height };
    setMapSize(layoutSize.current);
  }, []);
  const onRegionChangeComplete = useCallback((next: Region) => {
    const current = cameraRegion.current;
    const settled = settleRegion(current, next, layoutSize.current);
    if (settled === current) return;
    cameraRegion.current = settled;
    setRegion(settled);
  }, []);

  useEffect(() => {
    if (ready && tilesLoaded) return;
    const timer = setTimeout(() => setMapFailed(true), 10000);
    return () => clearTimeout(timer);
  }, [ready, mapAttempt, tilesLoaded]);

  useEffect(() => {
    const area = searchBounds;
    if (!ready || ('point' in search ? !search.point : !area)) return;
    setResults(current => ({ status: 'loading', search,
      places: current.search === search ? current.places : noPlaces }));
    return scheduleMarkers<MarkerPlace[]>(
      signal => 'category' in search && area ? api.mapPlaces(area, search.category, signal) :
        'point' in search && search.point ? api.nearby(search.point, search.radius, signal) : Promise.resolve(noPlaces),
      places => setResults({ status: 'loaded', search, places }),
      () => setResults(current => ({ ...current, status: 'error' })),
      'point' in search ? 0 : undefined,
    );
  }, [searchBounds, search, attempt, ready]);

  useEffect(() => {
    const id = placeId(target);
    if (id === null || !ready) return;
    const controller = new AbortController();
    setDetailError(false);
    void api.place(id, controller.signal).then(place => {
      if (controller.signal.aborted) return;
      const point = mapPoint(place.latitude, place.longitude);
      if (!point) { setDetailError(true); return; }
      setNearby(false);
      setCategory('');
      setFocus(place);
      setSelection(place);
      setOpenCluster(undefined);
      recenter(point);
    }).catch(() => { if (!controller.signal.aborted) setDetailError(true); });
    return () => controller.abort();
  }, [target, ready, recenter, detailAttempt]);

  async function locateUser() {
    if (locating) return;
    setLocating(true);
    setGps('');
    const result = await locate({
      requestForegroundPermissionsAsync: Location.requestForegroundPermissionsAsync,
      getCurrentPositionAsync: () => Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }),
    });
    setLocating(false);
    if (result.status !== 'found') {
      setPosition(undefined);
      setNearby(false);
      setGps(result.status === 'denied' ? 'mapDenied' : 'gpsRetry');
      return;
    }
    setPosition(result.point);
    setGps(result.accuracy === null || result.accuracy > 250 ? 'partialGps' : '');
    recenter(result.point);
  }

  const zoom = useCallback((factor: number) => {
    const current = cameraRegion.current;
    map.current?.animateToRegion({ ...current,
      latitudeDelta: Math.max(0.002, Math.min(32, current.latitudeDelta * factor)),
      longitudeDelta: Math.max(0.002, Math.min(32, current.longitudeDelta * factor)) }, 250);
  }, []);

  const selectCategory = useCallback((value: string) => {
    setSelection(undefined);
    setFocus(undefined);
    setOpenCluster(undefined);
    setCategory(value);
  }, []);
  const selectRadius = useCallback((value: number) => {
    setSelection(undefined);
    setOpenCluster(undefined);
    setRadius(value);
    if (position) recenter(position, value / 45);
  }, [position, recenter]);

  function select(place: MarkerPlace) {
    setOpenCluster(undefined);
    setSelection(place);
  }

  const hasSearch = ready && (nearby ? Boolean(position) : Boolean(displayBounds));
  const activeResults = hasSearch && results.search === search;
  const resultsError = activeResults && results.status === 'error';
  const visiblePlaces = activeResults ? results.places : noPlaces;
  const markers = useMemo(() => {
    const places = focus && !nearby && !category && !visiblePlaces.some(place => place.place_id === focus.place_id)
      ? [...visiblePlaces, focus] : visiblePlaces;
    return groupMarkers(places, region, mapSize, selection?.place_id);
  }, [visiblePlaces, focus, nearby, category, region, mapSize, selection?.place_id]);
  const cluster = markers.find(marker => marker.kind === 'cluster' && marker.key === openCluster);
  const listPlaces = cluster?.kind === 'cluster' ? cluster.places : nearby ? visiblePlaces : noPlaces;
  const retry = () => setAttempt(value => value + 1);

  return <SafeAreaView edges={['top', 'left', 'right']} style={[styles.screen, { direction: isRtl ? 'rtl' : 'ltr' }]}>
    <Text accessibilityRole="header" style={styles.title}>{nearby ? t('near') : t('countryMap')}</Text>
    <View style={styles.row}><TextInput accessibilityLabel={t('findOnMap')} placeholder={t('enterQuery')}
      placeholderTextColor={colors.muted} value={mapQuery}
      onChangeText={value => { setMapQuery(value); if (mapQueryError) setMapQueryError(''); }}
      onSubmitEditing={() => void findPlace()}
      style={[styles.button, { flex: 1, color: colors.ink, textAlign: isRtl ? 'right' : 'left' }]} />
      <Action disabled={!mapQuery.trim()} onPress={() => void findPlace()}>{t('find')}</Action></View>
    {mapQueryError ? <Text style={styles.message}>{t(mapQueryError)}</Text> : null}
    <Filters categories={filterCategories} category={category} nearby={nearby} radius={radius}
      onCategory={selectCategory} onRadius={selectRadius} />
    <View style={styles.mapFrame} onLayout={onMapLayout}>
      <MapView key={mapAttempt} userInterfaceStyle={colors.isDark ? 'dark' : 'light'} ref={map} style={StyleSheet.absoluteFill} initialRegion={initialRegion.current}
        onMapReady={() => { setReady(true); setMapFailed(false); }}
        onMapLoaded={() => { setTilesLoaded(true); setMapFailed(false); }}
        onRegionChangeComplete={onRegionChangeComplete} moveOnMarkerPress={false} showsMyLocationButton={false}
        onPress={() => { setSelection(undefined); setOpenCluster(undefined); }}>
        {markers.map(marker => marker.kind === 'pin' ?
          <Marker key={marker.key} coordinate={marker.point} accessibilityLabel={marker.place.name}
            stopPropagation onPress={() => select(marker.place)}
            pinColor={selection?.place_id === marker.place.place_id ? colors.copper : colors.green} /> :
          <Marker key={marker.key} coordinate={marker.point} accessibilityLabel={t('groupedPlaces', marker.places.length)}
            anchor={{ x: 0.5, y: 0.5 }} centerOffset={{ x: 0, y: 0 }} stopPropagation
            onPress={() => { setSelection(undefined); setOpenCluster(marker.key); }}>
            <View style={styles.cluster}><Text style={styles.activeText}>{marker.places.length}</Text></View>
          </Marker>)}
        {position && <Marker coordinate={position} title={t('position')} pinColor={colors.userPin} />}
      </MapView>
      <View style={isRtl ? styles.mapActionsRtl : styles.mapActions} pointerEvents="box-none">
        <ZoomControls zoom={zoom} />
        <Action onPress={() => void locateUser()} disabled={locating}>{locating ? t('locating') : t('locateMe')}</Action>
        {position && <Action active={nearby} onPress={() => {
          setNearby(!nearby);
          setOpenCluster(undefined);
          setSelection(undefined);
          if (!nearby) recenter(position, radius / 45);
        }}>{nearby ? t('mapsAll') : t('near')}</Action>}
      </View>
      {/* Status and previews must not resize the native map and trigger another region event. */}
      <View style={styles.footer} pointerEvents="box-none">
        {mapFailed && <View style={styles.noticeRow}>
          <Text style={styles.message}>{t('mapError')}</Text>
          <Action onPress={() => { setMapFailed(false); setReady(false); setTilesLoaded(Platform.OS === 'ios');
            initialRegion.current = cameraRegion.current;
            setMapAttempt(value => value + 1); }}>{t('retry')}</Action>
        </View>}
        {gps ? <Text accessibilityLiveRegion="polite" style={styles.notice}>{t(gps)}</Text> : null}
        {(!nearby && filters.state.status === 'error') && <View style={styles.noticeRow}>
          <Text style={styles.message}>{t('categoriesError')}</Text><Action onPress={filters.retry}>{t('retry')}</Action>
        </View>}
        {(resultsError || detailError) && <View style={styles.noticeRow}>
          <Text style={styles.message}>{detailError ? t('badPoint') : t('loadPlacesError')}</Text>
          <Action onPress={() => {
            if (detailError) setDetailAttempt(value => value + 1);
            if (resultsError) retry();
          }}>{t('retry')}</Action>
        </View>}
        {(!ready && !mapFailed || hasSearch && (!activeResults || results.status === 'loading')) &&
          <View style={styles.loading} pointerEvents="none">
            <ActivityIndicator accessibilityLabel={t('loadingMap')} color={colors.green} />
          </View>}
        {!nearby && !position && !gps && <Text style={styles.notice}>{t('locationOn')}</Text>}
        {ready && !nearby && !displayBounds && <Text style={styles.notice}>{t('zoomArea')}</Text>}
        {activeResults && results.status === 'loaded' && !markers.length &&
          <Text style={styles.notice}>{nearby ? t('noRadius') : t('noArea')}</Text>}
        {!nearby && activeResults && results.status === 'loaded' && visiblePlaces.length >= markerLimit &&
          <Text style={styles.notice}>{t('zoomMore')}</Text>}
        {selection && <View style={styles.card}>
          <Text numberOfLines={2} style={styles.name}>{selection.name}</Text>
          <Text style={styles.message}>{t(selection.category)}{selection.distance_km !== undefined
            ? ' · ' + formatDistance(selection.distance_km, lang) : ''}</Text>
          <View style={styles.row}>
            <Action onPress={() => router.push(placeHref(selection.place_id))}>{t('detailsLink')}</Action>
            <Action onPress={() => setSelection(undefined)}>{t('closePanel')}</Action>
          </View>
        </View>}
        {!selection && listPlaces.length > 0 && <View style={styles.card}>
          {cluster && <View style={styles.row}>
            <Text style={styles.message}>{t('groupedPlaces', listPlaces.length)}</Text>
            <Action onPress={() => {
              setOpenCluster(undefined);
              recenter(cluster.point, Math.max(0.002, cameraRegion.current.latitudeDelta * 0.45));
            }}>{t('zoom')}</Action>
            <Action onPress={() => setOpenCluster(undefined)}>{t('closePanel')}</Action>
          </View>}
          <ScrollView style={{ maxHeight: Math.min(height * 0.19, 145) }} keyboardShouldPersistTaps="handled">
            {listPlaces.map(place => <Pressable accessibilityRole="button" key={place.place_id} style={styles.listItem}
              onPress={() => {
                select(place);
                const point = mapPoint(place.latitude, place.longitude);
                if (point) recenter(point);
              }}>
              <Text style={styles.buttonText} numberOfLines={1}>{place.name}</Text>
              <Text style={styles.message}>{place.distance_km === undefined ? null : formatDistance(place.distance_km, lang)}</Text>
            </Pressable>)}
          </ScrollView>
        </View>}
      </View>
    </View>
  </SafeAreaView>;
}

const useStyles = themed(colors => StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.canvas, paddingHorizontal: 12, gap: 8 },
  title: { fontSize: 24, fontWeight: '800', color: colors.ink, marginTop: 4 },
  filters: { flexGrow: 0 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 7 },
  mapFrame: { flex: 1, minHeight: 120, borderRadius: 18, overflow: 'hidden', backgroundColor: colors.pale },
  mapActions: { position: 'absolute', top: 8, right: 8, alignItems: 'flex-end', gap: 5 },
  mapActionsRtl: { position: 'absolute', top: 8, left: 8, alignItems: 'flex-start', gap: 5 },
  disabled: { opacity: .5 },
  button: { minHeight: 44, minWidth: 44, paddingHorizontal: 10, justifyContent: 'center',
    alignItems: 'center', backgroundColor: colors.white, borderWidth: 1, borderRadius: 12, borderColor: colors.line },
  active: { backgroundColor: colors.green, borderColor: colors.green },
  buttonText: { color: colors.green, fontWeight: '700' },
  activeText: { color: colors.white },
  footer: { position: 'absolute', bottom: 8, left: 8, right: 8, gap: 5 },
  loading: { alignSelf: 'flex-start', backgroundColor: colors.white, padding: 6, borderRadius: 12 },
  cluster: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center',
    backgroundColor: colors.green, borderRadius: 22, borderWidth: 2, borderColor: colors.white },
  message: { color: colors.muted, fontSize: 13, flexShrink: 1 },
  notice: { alignSelf: 'flex-start', color: colors.ink, fontSize: 13,
    backgroundColor: colors.white, borderRadius: 10, paddingHorizontal: 8, paddingVertical: 5 },
  noticeRow: { flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start',
    backgroundColor: colors.white, borderRadius: 12, padding: 5, gap: 7 },
  card: { padding: 9, borderRadius: 14, backgroundColor: colors.white, gap: 4 },
  name: { color: colors.ink, fontSize: 16, fontWeight: '800' },
  listItem: { minHeight: 44, justifyContent: 'center', borderBottomWidth: 1, borderColor: colors.line },
}));
