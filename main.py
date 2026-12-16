import streamlit as st
import geopandas as gpd
from zona_utm import calcular_utm
import folium
from streamlit_folium import folium_static,st_folium
from rasterio.io import MemoryFile
from rasterio.mask import mask
import numpy as np
from utils import color_map, value_to_class
import cv2
from folium.raster_layers import ImageOverlay
import pandas as pd
import plotly.express as px


#ESTRUTURAS DO LAYOUT DO SITE
st.header('Estudo de caso WebGIS')
st.write('')
st.write('')
st.sidebar.title('Menu')
poligono_subido = st.sidebar.file_uploader('Escolha o polígono a ser analisado')
raster_subido = st.sidebar.file_uploader('Escolha o raster a ser analisado (Mapbiomas)')

#DENOMINANDO VARIAVEIS PARA OS ARQUIVOS DE DADOS
embargos = 'dados/embargos/embargos_ibama.parquet'
desmatamentos = 'dados/mapbiomas_alertas/mapbiomas_ms_alertas.parquet'
tis = 'dados/tis_poligonais/tis.parquet'

#FNÇOES PARA ABRIR OS ARQUIVOS DE DADOS
if poligono_subido:
    poligono_analise = gpd.read_file(poligono_subido)

    @st.cache_resource
    def abrir_embargo():
        gdf_embargo = gpd.read_parquet(embargos)
        return gdf_embargo
    @st.cache_resource
    def abrir_desmatamento():
        gdf_desmat = gpd.read_parquet(desmatamentos)
        return gdf_desmat
    @st.cache_resource
    def abrir_tis():
        gdf_ti = gpd.read_parquet(tis)
        return gdf_ti
    gdf_embargo = abrir_embargo()
    gdf_desmat = abrir_desmatamento()
    gdf_ti = abrir_tis()
    gdf_embargo = gdf_embargo.drop(columns=['nom_pessoa','cpf_cnpj_i','cpf_cnpj_s',
    'end_pessoa','des_bairro','num_cep','num_fone','data_tad','dat_altera',
    'data_cadas','data_geom','dt_carga'])

    #ANÁLISES GEOESPACIAIS (INTERSECT E OVERLAY)
    entrada_embargo = gpd.sjoin(gdf_embargo,poligono_analise,how ='inner', predicate='intersects')
    entrada_embargo = gpd.overlay(entrada_embargo,poligono_analise,how='intersection')

    entrada_desmat = gpd.sjoin(gdf_desmat,poligono_analise,how ='inner', predicate='intersects')
    entrada_desmat = gpd.overlay(entrada_desmat,poligono_analise,how='intersection')

    entrada_tis = gpd.sjoin(gdf_ti,poligono_analise,how ='inner', predicate='intersects')
    entrada_tis = gpd.overlay(entrada_tis,poligono_analise,how='intersection')

    #DISSOLVENDO E CALCULANDO A ÁREA DE DESMATAMENTO(com utm automatico)
    epsg_arquivo = calcular_utm(poligono_analise)
    area_desmat = entrada_desmat.dissolve(by=None)
    area_desmat = area_desmat.to_crs(epsg = epsg_arquivo)

    area_embargos = entrada_embargo.dissolve(by=None)
    area_embargos = area_embargos.to_crs(epsg = epsg_arquivo)

    area_tis = entrada_tis.dissolve(by=None)
    area_tis = area_tis.to_crs(epsg = epsg_arquivo)

    #ADICIONANDO RASTER AO MAPA JA RECORTADO PELO POLIGONO DE ANALISE
    with MemoryFile(raster_subido.getvalue()) as memfile: #Salvando o arquivo raster em memória para não precisar salvar no disco
        with memfile.open() as src: #Transformando o arquivo em um objeto rasterio para poder manipular
            
            if poligono_analise.crs != src.crs: #Testando se o CRS do polígono de análise é diferente do CRS do raster
                poligono_analise = poligono_analise.to_crs(src.crs) #Igualando o CRS do polígono de análise com o CRS do raster para poder recortar o raster corretamente

            geometries = poligono_analise.geometry
            out_image, out_transform = mask(src, geometries, crop=True)
            out_image = out_image[0] #Selecionando a primeira banda do raster (caso o raster tenha mais de uma banda)
            
            #EXTRAINDO ALTURA E LARGURA DA IMAGEM
            height, width = out_image.shape
            rgb_image = np.zeros((height, width, 4), dtype=np.uint8) #Criando uma imagem RGB com 4 canais (RGBA) para poder adicionar transparência

            for value, color in color_map.items(): #Iterando sobre o dicionário de cores para mapear os valores do raster para as cores correspondentes
                rgb_image[out_image == value] = color #Atribuindo a cor correspondente ao valor do raster na imagem RGB

            resized_image = cv2.resize(rgb_image, (width, height), interpolation=cv2.INTER_NEAREST) #Redimensionando a imagem para o tamanho original do raster
            min_x, min_y = out_transform * (0, 0) #Calculando as coordenadas do canto inferior esquerdo da imagem
            max_x, max_y = out_transform * (width, height) #Calculando as coordenadas do canto superior direito da imagem
            bounds = [[min_y, min_x], [max_y, max_x]] #Criando uma lista com as coordenadas do canto inferior esquerdo e do canto superior direito da imagem para poder adicionar a imagem ao mapa
            

    #DEFININDO COLUNAS PARA O LAYOUT DO SITE
    col1,col2,col3 = st.columns(3)
    with col1:
        st.subheader('Área de desmatamento (ha)')
        if len(area_desmat) == 0:
            st.subheader('0')
        else:
            area_desmat['area'] = area_desmat.area/10000
            st.subheader(str(round(area_desmat.loc[0,'area'], 2)))

    with col2:
        st.subheader('Área de embargos (ha)')
        if len(area_embargos) == 0:
            st.subheader('0')
        else:
            area_embargos['area'] = area_embargos.area/10000
            st.subheader(str(round(area_embargos.loc[0,'area'], 2)))

    with col3:
        st.subheader('Área de TIs (ha)')
        if len(area_tis) == 0:
            st.subheader('0')
        else:
            area_tis['area'] = area_tis.area/10000
            st.subheader(str(round(area_tis.loc[0,'area'], 2)))

    #PLOTANDO MAPA NA TELA COM ZOOM AUTOMATICO PARA O POLIGONO DE ANÁLISE
    centroid_x = poligono_analise.centroid.x.iloc[0]
    centroid_y = poligono_analise.centroid.y.iloc[0]
    m = folium.Map(location=[centroid_y,centroid_x],zoom_start=8,tiles='Esri World Imagery') # Plotando o mapa com o centro no polígono de análise e com zoom inicial de 8
    ImageOverlay(
    image=resized_image,
    bounds=bounds, #Adicionando a imagem ao mapa com as coordenadas calculadas
    opacity=0.7, #Adicionando opacidade à imagem para poder visualizar o mapa base por baixo
    name = 'Mapbiomas coleção 9', # Adicionando um nome para a camada da imagem no mapa 
    interactive=True, #Adicionando interatividade à imagem para poder clicar na imagem e ver as informações do pixel
    cross_origin=False, #Adicionando a opção de cross_origin para evitar problemas de CORS ao carregar a imagem
    zindex=1, #Adicionando um zindex para a imagem para que ela fique acima das outras camadas do mapa
    ).add_to(m) #Adicionando a imagem ao mapa
    
    minx,miny,maxx,maxy = poligono_analise.total_bounds
    bounds = [[miny,minx],[maxy,maxx]]
    m.fit_bounds(bounds)

    
    #CRIANDO FUNÇÃO PARA ESTILO DE CAMADAS
    def style_function_desmat(x): return{
        
        'fillColor': 'red',
        'color': 'black',
        'weight': 1,
        'fillOpacity': 0.6
    }

    def style_function_embargo(x): return{
        
        'fillColor': 'orange',
        'color': 'black',
        'weight': 1,
        'fillOpacity': 0.6
    }

    def style_function_tis(x): return{
        
        'fillColor': 'yellow',
        'color': 'black',
        'weight': 1,
        'fillOpacity': 0.6
    }
    #ADICIONANDO CAMADAS AO MAPA
    #Adicionando o polígono de análise
    poligono_analise_geom = gpd.GeoDataFrame(poligono_analise,columns=['geometry'])
    folium.GeoJson(poligono_analise_geom, name='Polígono analisado').add_to(m)
    
    #Adicionando a camada de embargos
    entrada_embargo_geom = gpd.GeoDataFrame(entrada_embargo,columns=['geometry'])
    folium.GeoJson(entrada_embargo_geom, name='Área de embargos', style_function=style_function_embargo).add_to(m)

    #Adicionando a camada de terras indigenas
    entrada_tis_geom = gpd.GeoDataFrame(entrada_tis,columns=['geometry'])
    folium.GeoJson(entrada_tis_geom, name='Área de TIs', style_function=style_function_tis).add_to(m)

    #Adicionando a camada de desmatamento
    entrada_desmat_geom = gpd.GeoDataFrame(entrada_desmat,columns=['geometry'])
    folium.GeoJson(entrada_desmat_geom, name='Área de desmatamento', style_function=style_function_desmat).add_to(m)
    folium.LayerControl().add_to(m)#Adicionando controle de camadas ao mapa

    st_folium(m, width='100%') #Plotarndo o mapa na tela com largura de 100% da tela do site

    unique_values, counts = np.unique(out_image, return_counts=True) #Calculando os valores únicos do raster e a quantidade de pixels de cada valor
    st.write('Áreas em hectares: ')
    for value, count in zip(unique_values, counts):
        class_name = value_to_class.get(value,"Unknown") #Pegando o nome da classe correspondente ao valor do raster, caso não exista, retorna 'Unknown'
        area_ha = (count * 900) / 10000 #Calculando a área em hectares, considerando que cada pixel tem 30x30 metros (900 m²)
        st.write(f'{class_name}: {area_ha:.2f} ha') #Escrevendo na tela o nome da classe e a área em hectares com duas casas decimais
        

    #INSERINDO GRÁFICOS
    df_desmat = pd.DataFrame(entrada_desmat).drop(columns=['geometry']) #Criando um dataframe com os dados de desmatamento para poder plotar gráficos
    df_embargo = pd.DataFrame(entrada_embargo).drop(columns=['geometry']) #Criando um dataframe com os dados de embargos para poder plotar gráficos
    df_ti = pd.DataFrame(entrada_tis).drop(columns=['geometry']) #Criando um dataframe com os dados de TIs para poder plotar gráficos

    col1_graf,col2_graf,col3_graf,col4_graf = st.columns(4) #Criando 4 colunas para plotar os gráficos lado a lado
    tema_grafico = col1_graf.selectbox('Selecione o tema do gráfico', options = ['Embargos','Desmatamento','Terras Indígenas']) #Criando um selectbox para selecionar o tema do gráfico
    
    if tema_grafico == 'Embargos': #Selecionando o tema do gráfico como Embargos
        df_analisado = df_embargo # Selecionando o tema do gráfico como Embargo
    elif tema_grafico == 'Desmatamento': #Selecionando o tema do gráfico como Desmatamento
        df_analisado = df_desmat #Selecionando o tema do gráfico como Desmatamento
    elif tema_grafico == 'Terras Indígenas': #Selecionando o tema do gráfico como Terras Indígenas
        df_analisado = df_ti #Selecionando o tema do gráfico como Terras Indígenas

    tipo_grafico = col2_graf.selectbox('Selecione o tipo do gráfico', options = ['box','bar','line','scater', 'violin', 'histogram' ],index = 5 ) #Criando um selectbox para selecionar o tipo do gráfico
    plot_func = getattr(px,tipo_grafico) #Pegando a função do plot do tipo de gráfico selecionado
    x_val = col3_graf.selectbox('Selecione o eixo X do gráfico', options = df_analisado.columns, index=6) #Criando um selectbox para selecionar o eixo X do gráfico
    y_val = col4_graf.selectbox('Selecione o eixo Y do gráfico', options = df_analisado.columns, index=6) #Criando um selectbox para selecionar o eixo Y do gráfico

    plot = plot_func(df_analisado, x=x_val, y=y_val) #Plotando o gráfico com os valores selecionados
    st.plotly_chart(plot, use_container_width=True) #Plotando o gráfico na tela
    

else:
    st.warning('Suba os arquivos para iniciar o WebGIS')

