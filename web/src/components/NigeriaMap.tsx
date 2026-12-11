import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Map, NavigationControl, useControl, type MapRef } from "react-map-gl/maplibre";
import { MapboxOverlay, type MapboxOverlayProps } from "@deck.gl/mapbox";
import { ColumnLayer, ScatterplotLayer } from "@deck.gl/layers";
import type { PickingInfo } from "@deck.gl/core";
import "maplibre-gl/dist/maplibre-gl.css";
import {
  columnFillColor,
  coverageMarkerColor,
  elevationForMetric,
  formatArchiveAsOf,
  formatMetricValue,
  maxMetric,
  metricIntensity,
  metricLabel,
  type MapMetric,
  type StateMetric,
} from "../map/fixtures";
import { useTheme } from "../hooks/useTheme";

type NigeriaMapProps = {
  metric: MapMetric;
  selectedId: string | null;
  /** Full national series (live or demo); focus filters the layer. */
  data: StateMetric[];
  /** State code from the shared facet bar — filters columns + flies camera. */
  focusId?: string | null;
  /** When true, skip 3D columns and show coverage markers on the basemap. */
  coverageMode?: boolean;
  /** State codes with registered sources (marker emphasis in coverage mode). */
  sourceStateIds?: ReadonlySet<string>;
  onSelect: (row: StateMetric | null) => void;
};

const LIGHT_STYLE = "https://basemaps.cartocdn.com/gl/positron-nolabels-gl-style/style.json";
const DARK_STYLE = "https://basemaps.cartocdn.com/gl/dark-matter-nolabels-gl-style/style.json";

const NATIONAL_VIEW = {
  longitude: 8.1,
  latitude: 9.2,
  zoom: 5.15,
  pitch: 38,
  bearing: -8,
};

const COVERAGE_VIEW = {
  longitude: 8.1,
  latitude: 9.2,
  zoom: 5.05,
  pitch: 18,
  bearing: -4,
};

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function DeckGLOverlay(props: MapboxOverlayProps) {
  const overlay = useControl<MapboxOverlay>(() => new MapboxOverlay(props));
  overlay.setProps(props);
  return null;
}

function viewForFocus(row: StateMetric | null, coverageMode: boolean) {
  if (row === null) {
    return coverageMode ? COVERAGE_VIEW : NATIONAL_VIEW;
  }
  return {
    longitude: row.lng,
    latitude: row.lat,
    zoom: coverageMode ? 6.6 : 7.2,
    pitch: coverageMode ? 22 : 42,
    bearing: coverageMode ? -6 : -12,
  };
}

export function NigeriaMap({
  metric,
  selectedId,
  data,
  focusId = null,
  coverageMode = false,
  sourceStateIds = new Set(),
  onSelect,
}: NigeriaMapProps) {
  const { theme } = useTheme();
  const mapRef = useRef<MapRef>(null);
  const allRows = data;
  const focusCode = focusId?.trim().toUpperCase() || null;
  const rows = useMemo(() => {
    if (!focusCode) {
      return allRows;
    }
    return allRows.filter((row) => row.id === focusCode);
  }, [allRows, focusCode]);
  // Keep national scale so a single focused column keeps relative intensity.
  const ceiling = useMemo(() => maxMetric(allRows, metric), [allRows, metric]);
  const [viewState, setViewState] = useState(coverageMode ? COVERAGE_VIEW : NATIONAL_VIEW);

  useEffect(() => {
    const focused = focusCode ? (allRows.find((row) => row.id === focusCode) ?? null) : null;
    const next = viewForFocus(focused, coverageMode);
    const map = mapRef.current?.getMap();
    if (map) {
      map.flyTo({
        center: [next.longitude, next.latitude],
        zoom: next.zoom,
        pitch: next.pitch,
        bearing: next.bearing,
        duration: 900,
      });
    } else {
      setViewState(next);
    }
  }, [focusCode, allRows, coverageMode]);

  const layers = useMemo(() => {
    if (coverageMode) {
      return [
        new ScatterplotLayer<StateMetric>({
          id: "state-coverage-markers",
          data: rows,
          pickable: true,
          radiusUnits: "meters",
          radiusMinPixels: 5,
          radiusMaxPixels: 18,
          getPosition: (d) => [d.lng, d.lat],
          getRadius: (d) => (sourceStateIds.has(d.id) ? 28_000 : 18_000),
          getFillColor: (d) => coverageMarkerColor(d.id === selectedId, sourceStateIds.has(d.id)),
          getLineColor: [232, 242, 236, 90],
          lineWidthMinPixels: 1,
          stroked: true,
          updateTriggers: {
            getRadius: [sourceStateIds],
            getFillColor: [selectedId, sourceStateIds],
          },
        }),
      ];
    }
    return [
      new ColumnLayer<StateMetric>({
        id: "state-columns",
        data: rows,
        diskResolution: 24,
        radius: focusCode ? 22_000 : 16_000,
        extruded: true,
        pickable: true,
        elevationScale: 1,
        material: {
          ambient: 0.45,
          diffuse: 0.7,
          shininess: 24,
          specularColor: [40, 40, 40],
        },
        getPosition: (d) => [d.lng, d.lat],
        getElevation: (d) => elevationForMetric(d, metric, ceiling),
        getFillColor: (d) =>
          columnFillColor(metricIntensity(d, metric, ceiling), metric, d.id === selectedId),
        updateTriggers: {
          getElevation: [metric, ceiling],
          getFillColor: [metric, selectedId, ceiling],
        },
      }),
    ];
  }, [rows, metric, selectedId, ceiling, focusCode, coverageMode, sourceStateIds]);

  const onClick = useCallback(
    (info: PickingInfo) => {
      if (info.object) {
        onSelect(info.object as StateMetric);
      } else if (!focusCode) {
        onSelect(null);
      }
    },
    [onSelect, focusCode],
  );

  const getTooltip = useCallback(
    (info: PickingInfo) => {
      const row = info.object as StateMetric | undefined;
      if (!row) {
        return null;
      }
      if (coverageMode) {
        const hint = sourceStateIds.has(row.id)
          ? "Sources registered · awaiting tenders"
          : "No archive value yet";
        return {
          html: `<strong>${escapeHtml(row.name)}</strong><br/>${escapeHtml(hint)}`,
          style: {
            background: "var(--bg-elevated, #fff)",
            color: "var(--ink, #14261c)",
            border: "1px solid var(--line, #c5d4c8)",
            fontFamily: "var(--font-body, sans-serif)",
            fontSize: "13px",
            padding: "8px 10px",
            borderRadius: "4px",
          },
        };
      }
      const archiveNote = formatArchiveAsOf(row);
      const archiveHtml = archiveNote ? `<br/><span>${escapeHtml(archiveNote)}</span>` : "";
      return {
        html: `<strong>${escapeHtml(row.name)}</strong><br/>${escapeHtml(metricLabel(metric))}: ${escapeHtml(formatMetricValue(row, metric))}${archiveHtml}`,
        style: {
          background: "var(--bg-elevated, #fff)",
          color: "var(--ink, #14261c)",
          border: "1px solid var(--line, #c5d4c8)",
          fontFamily: "var(--font-body, sans-serif)",
          fontSize: "13px",
          padding: "8px 10px",
          borderRadius: "4px",
        },
      };
    },
    [metric, coverageMode, sourceStateIds],
  );

  return (
    <div
      className={`nigeria-map${coverageMode ? " nigeria-map--coverage" : ""}`}
      data-testid="nigeria-map"
      data-coverage-mode={coverageMode ? "true" : "false"}
      data-focus-id={focusCode ?? ""}
      data-selected-id={selectedId ?? ""}
    >
      <Map
        ref={mapRef}
        {...viewState}
        onMove={(event) => setViewState(event.viewState)}
        mapStyle={theme === "dark" ? DARK_STYLE : LIGHT_STYLE}
        style={{ width: "100%", height: "100%" }}
        attributionControl={false}
      >
        <NavigationControl position="top-right" showCompass={false} />
        <DeckGLOverlay layers={layers} interleaved onClick={onClick} getTooltip={getTooltip} />
      </Map>
    </div>
  );
}
