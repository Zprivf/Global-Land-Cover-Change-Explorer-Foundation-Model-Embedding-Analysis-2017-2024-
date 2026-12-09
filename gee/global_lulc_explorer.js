var defaultGeometry =
  /* color: #d63000 */
  /* shown: false */
  /* displayProperties: [
    {
      "type": "rectangle"
    }
  ] */
  ee.Geometry.Polygon(
    [[[13.04163428981659, 14.394625579237691],
    [13.04163428981659, 12.440263628461715],
    [15.26087257106659, 12.440263628461715],
    [15.26087257106659, 14.394625579237691]]], null, false);

// --- UI SETUP FOR SPLIT SCREEN ---
var leftMap = ui.Map();
var rightMap = ui.Map();

// Link the maps so they pan and zoom together.
var linker = ui.Map.Linker([leftMap, rightMap]);

// Create a SplitPanel to hold the adjacent maps.
var splitPanel = ui.SplitPanel({
  firstPanel: leftMap,
  secondPanel: rightMap,
  orientation: 'horizontal',
  wipe: true,
  style: { stretch: 'both' }
});

// Set the SplitPanel as the only thing in the UI root.
ui.root.clear();
ui.root.add(splitPanel);
// ---------------------------------

// Load collection.
var dataset = ee.ImageCollection('GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL');

// Visualize three axes of the embedding space as an RGB.
var visParams = { min: -0.3, max: 0.3, bands: ['A01', 'A16', 'A63'] };

// Define constants and active state.
var startYear = 2017;
var endYear = 2024;
var defaultWaterPoint = ee.Geometry.Point(14.15, 13.52);
var currentGeometry = defaultGeometry;
var currentPoint = defaultWaterPoint;
var isDrawing = false;

// Configure drawing tools on the left map for custom bounding boxes.
var drawingTools = leftMap.drawingTools();
drawingTools.setShown(false);
drawingTools.setLinked(false);
drawingTools.setDrawModes(['rectangle', 'polygon']);

var clearDrawingLayers = function () {
  while (drawingTools.layers().length() > 0) {
    drawingTools.layers().remove(drawingTools.layers().get(0));
  }
};

// Side panel holding box-drawing controls above the charts.
var boxInfoLabel = ui.Label('Box: Default Lake Chad', { fontSize: '11px', color: '#333' });
var statusLabel = ui.Label(
  'Click map to pick reference land cover, or draw a region.',
  { fontSize: '11px', color: 'gray', margin: '4px 0 0 0' }
);

var readmePanel = ui.Panel([
  ui.Label('How to Use:', { fontWeight: 'bold', fontSize: '12px', margin: '4px 0 2px 0' }),
  ui.Label('• To plot a box, click "Draw Box" and drag on the left map.', { fontSize: '11px', margin: '0 0 2px 0' }),
  ui.Label('• To plot a polygon, click "Draw Polygon", click vertices to shape, and double-click to complete.', { fontSize: '11px', margin: '0 0 2px 0' }),
  ui.Label('• To set a reference point, click anywhere inside the map where you would like the similarity compared against.', { fontSize: '11px', margin: '0 0 2px 0' }),
  ui.Label('• To change comparison years, change years on the left and right panels.', { fontSize: '11px', margin: '0 0 2px 0' }),
  ui.Label('• Note: Background maps use 3 dimensions (A01, A16, A63) for RGB visualization, but analysis calculations use the full 64-dimensional embedding space.', { fontSize: '11px', color: '#555', margin: '2px 0 6px 0' })
], ui.Panel.Layout.flow('vertical'), { padding: '4px', backgroundColor: '#f9f9f9', border: '1px solid #ddd' });

var drawBoxButton = ui.Button({
  label: 'Draw Box',
  style: { stretch: 'horizontal' }
});

var drawPolygonButton = ui.Button({
  label: 'Draw Polygon',
  style: { stretch: 'horizontal' }
});

var resetBoxButton = ui.Button({
  label: 'Reset Box',
  style: { stretch: 'horizontal' }
});

var controlPanel = ui.Panel(
  [
    ui.Label('Analysis Region (Polygon)', { fontWeight: 'bold', fontSize: '13px', margin: '0 0 4px 0' }),
    readmePanel,
    ui.Panel([drawBoxButton, drawPolygonButton], ui.Panel.Layout.flow('horizontal'), { stretch: 'horizontal' }),
    ui.Panel([resetBoxButton], ui.Panel.Layout.flow('horizontal'), { stretch: 'horizontal' }),
    boxInfoLabel,
    statusLabel
  ],
  ui.Panel.Layout.flow('vertical'),
  { padding: '4px 4px 8px 4px' }
);

var chartPanel = ui.Panel([], ui.Panel.Layout.flow('vertical'));
var mainPanel = ui.Panel(
  [controlPanel, chartPanel],
  ui.Panel.Layout.flow('vertical'),
  { width: '360px', position: 'bottom-left' }
);
leftMap.add(mainPanel);

// Helper to display the active analysis box outline on both maps.
var updateBoxLayer = function (box) {
  var outline = ee.Image().byte().paint(ee.FeatureCollection([ee.Feature(box)]), 0, 2);
  var vis = { palette: ['#ffd700'] };
  leftMap.layers().set(1, ui.Map.Layer(outline, vis, 'Analysis Box'));
  rightMap.layers().set(1, ui.Map.Layer(outline, vis, 'Analysis Box'));
};

var updateBoxInfoLabel = function (box, isDefault) {
  if (isDefault) {
    boxInfoLabel.setValue('Box: Default Lake Chad');
    return;
  }
  boxInfoLabel.setValue('Box: Custom (calculating area...)');
  box.area(10).divide(1e6).evaluate(function (km2, err) {
    if (err || km2 === null || km2 === undefined) {
      boxInfoLabel.setValue('Box: Custom');
    } else {
      boxInfoLabel.setValue('Box: Custom (~' + Math.round(km2).toLocaleString() + ' km²)');
    }
  });
};

var stopDrawingMode = function () {
  drawingTools.stop();
  drawingTools.setShape(null);
  isDrawing = false;
  drawBoxButton.setLabel('Draw Box');
  drawPolygonButton.setLabel('Draw Polygon');
  statusLabel.setValue('Click map to pick reference land cover, or draw a region.');
};

// Function to run analysis based on a selected reference point within currentGeometry.
var runAnalysis = function (point) {
  currentPoint = point;
  chartPanel.clear();
  chartPanel.add(ui.Label('Calculating for selected point...'));

  leftMap.layers().set(2, ui.Map.Layer(point, { color: 'red' }, 'Selected Reference Point'));

  var analysisBounds = currentGeometry.union(point, 1);

  // 1. Get the reference embedding from the selected point in 2017.
  var image2017 = dataset.filterDate('2017-01-01', '2018-01-01').filterBounds(analysisBounds).mosaic();
  var refEmbedding = image2017.reduceRegion({
    reducer: ee.Reducer.first(),
    geometry: point,
    scale: 10
  });

  // Convert the reference dictionary to a constant image for math.
  var refVectorImg = ee.Image.constant(refEmbedding.values(image2017.bandNames()));

  var similaritySeries = ee.List([]);
  var areaSeries = ee.List([]);

  // 2. Loop through each year to calculate similarity to the REFERENCE point.
  for (var year = startYear; year <= endYear; year++) {
    var currentYearImg = dataset
      .filterDate(year + '-01-01', (year + 1) + '-01-01')
      .filterBounds(analysisBounds)
      .mosaic();

    // Dot product between current pixel and the reference point embedding.
    var classSimilarity = currentYearImg.multiply(refVectorImg).reduce(ee.Reducer.sum());

    // Similarity at the point itself (for the first chart).
    var pointVal = classSimilarity.reduceRegion({
      reducer: ee.Reducer.first(),
      geometry: point,
      scale: 10
    }).getNumber('sum');

    similaritySeries = similaritySeries.add(ee.Feature(null, {
      'year': year,
      'similarity': pointVal
    }));

    // Calculate AREA in km2 where similarity to reference is > 0.9 (Classification).
    var classMask = classSimilarity.gt(0.9);
    var areaStats = ee.Image.pixelArea().updateMask(classMask).reduceRegion({
      reducer: ee.Reducer.sum(),
      geometry: currentGeometry,
      scale: 100,
      maxPixels: 1e13,
      bestEffort: true
    });
    var areaKm2 = ee.Number(
      ee.Algorithms.If(areaStats.get('area'), areaStats.get('area'), 0)
    ).divide(1e6); // Convert m2 to km2

    areaSeries = areaSeries.add(ee.Feature(null, {
      'year': year,
      'area_km2': areaKm2
    }));
  }

  // 3. Update Charts.
  var pointChart = ui.Chart.feature.byFeature({
    features: ee.FeatureCollection(similaritySeries),
    xProperty: 'year',
    yProperties: ['similarity']
  }).setOptions({
    title: 'POI Consistency (vs 2017 Ref)',
    hAxis: { title: 'Year', format: '####' },
    vAxis: { title: 'Cosine Similarity', viewWindow: { min: 0.7, max: 1 } },
    series: { 0: { color: 'red' } }
  });

  var areaChart = ui.Chart.feature.byFeature({
    features: ee.FeatureCollection(areaSeries),
    xProperty: 'year',
    yProperties: ['area_km2']
  }).setOptions({
    title: 'Land Cover Area (Similarity > 0.9)',
    hAxis: { title: 'Year', format: '####' },
    vAxis: { title: 'Area (km²)' },
    series: { 0: { color: 'blue' } }
  });

  chartPanel.clear();
  chartPanel.add(pointChart);
  chartPanel.add(areaChart);
  chartPanel.add(ui.Label('Click map to change reference land cover', { fontSize: '10px', color: 'gray' }));
};

// --- INTERACTION: Draw Box, Reset Box, and Click Map ---
drawBoxButton.onClick(function () {
  if (isDrawing) {
    stopDrawingMode();
    return;
  }
  isDrawing = true;
  drawBoxButton.setLabel('Cancel Draw');
  drawPolygonButton.setLabel('Draw Polygon');
  statusLabel.setValue('Click and drag on the left map to draw a rectangular box.');
  clearDrawingLayers();
  drawingTools.setShape('rectangle');
  drawingTools.draw();
});

drawPolygonButton.onClick(function () {
  if (isDrawing) {
    stopDrawingMode();
    return;
  }
  isDrawing = true;
  drawPolygonButton.setLabel('Cancel Draw');
  drawBoxButton.setLabel('Draw Box');
  statusLabel.setValue('Click vertices on the left map to draw a polygon. Double-click to finish.');
  clearDrawingLayers();
  drawingTools.setShape('polygon');
  drawingTools.draw();
});

resetBoxButton.onClick(function () {
  if (isDrawing) {
    stopDrawingMode();
  }
  clearDrawingLayers();
  currentGeometry = defaultGeometry;
  updateBoxLayer(currentGeometry);
  updateBoxInfoLabel(currentGeometry, true);
  leftMap.centerObject(currentGeometry, 9);
  runAnalysis(defaultWaterPoint);
});

drawingTools.onDraw(function (newGeometry) {
  clearDrawingLayers();
  stopDrawingMode();
  currentGeometry = newGeometry;
  updateBoxLayer(currentGeometry);
  updateBoxInfoLabel(currentGeometry, false);

  // Keep current point if inside the new box; otherwise move it to the box centroid.
  var nextPoint = ee.Geometry(ee.Algorithms.If(
    currentGeometry.contains(currentPoint, 1),
    currentPoint,
    currentGeometry.centroid(1)
  ));
  runAnalysis(nextPoint);
});

// Click map to select land cover type.
leftMap.onClick(function (coords) {
  if (isDrawing) {
    return;
  }
  var clickedPoint = ee.Geometry.Point([coords.lon, coords.lat]);
  runAnalysis(clickedPoint);
});

// --- Year Selectors for Embeddings ---
var years = ['2017', '2018', '2019', '2020', '2021', '2022', '2023', '2024'];

var updateMapLayer = function (map, year) {
  var img = dataset.filterDate(year + '-01-01', (parseInt(year, 10) + 1) + '-01-01')
    .mosaic();
  var layer = ui.Map.Layer(img, visParams, year + ' Embeddings');
  map.layers().set(0, layer);
};

var leftSelect = ui.Select({
  items: years,
  value: '2017',
  onChange: function (year) { updateMapLayer(leftMap, year); }
});

var rightSelect = ui.Select({
  items: years,
  value: '2024',
  onChange: function (year) { updateMapLayer(rightMap, year); }
});

leftMap.add(ui.Panel([ui.Label('Left Year:'), leftSelect], ui.Panel.Layout.flow('horizontal'), { position: 'top-left' }));
rightMap.add(ui.Panel([ui.Label('Right Year:'), rightSelect], ui.Panel.Layout.flow('horizontal'), { position: 'top-right' }));

// Initialize Map layers and initial Lake Chad analysis.
updateMapLayer(leftMap, '2017');
updateMapLayer(rightMap, '2024');
updateBoxLayer(currentGeometry);
runAnalysis(defaultWaterPoint);

// Set view.
leftMap.centerObject(defaultGeometry, 9);
leftMap.setOptions('SATELLITE');
rightMap.setOptions('SATELLITE');