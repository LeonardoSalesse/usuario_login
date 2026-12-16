import math
import geopandas as gpd

def calcular_utm(gdf):
    gdf = gdf.dissolve(by=None)
    centroid = gdf.centroid.iloc[0]
    zona = math.ceil((centroid.x+180)/6)
    if centroid.y > 0:
        epsg = 32600 + zona
    else:
        epsg = 32700 + zona
    return epsg