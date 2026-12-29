begin;

DROP TABLE IF EXISTS ventas_diarias_elt;
DROP TABLE IF EXISTS cuarentena_elt;
DROP TABLE IF EXISTS ventas_limpias_elt;
DROP TABLE IF EXISTS ventas_procesadas_elt;

create table ventas_procesadas_elt as 
with sin_duplicado as (
select distinct *
from ventas_crudas vc 

), normalizado_pais as (
select *,
case when lower(trim(pais)) in ('pa','panamá','panama') then 'PA'
	 when lower(trim(pais)) in ('estados unidos','us','usa') then 'US'
	 when lower(trim(pais)) in ('mexico','mx','méxico') then 'MX'
	 when lower(trim(pais)) in ('colombia','co') then 'CO'
	 when lower(trim(pais)) in ('cr','costa rica') then 'CR'
end as pais_std
from sin_duplicado)
, normalizado_monedas as (
 SELECT *,
 case 
	 when lower(trim(moneda)) in ('crc','colones','₡') then 'CRC'
	 when lower(trim(moneda)) in ('mx','mxn','mx$') then 'MXN'
	 when lower(trim(moneda)) in ('pesos colombianos','cop','col$') then 'COP'
	 when lower(trim(moneda)) in ('us$','usd','us','dolares') then 'USD'
	 WHEN TRIM(moneda) IN ('$', '') OR moneda IS NULL THEN
                CASE pais_std
                    WHEN 'CR' THEN 'CRC'
                    WHEN 'CO' THEN 'COP'
                    WHEN 'PA' THEN 'USD'
                    WHEN 'US' THEN 'USD'
                    WHEN 'MX' THEN 'MXN'
                END
        END AS moneda_std
 from normalizado_pais
), parsear_fecha as (
	select *, 
	date(case
		when pais_std ='CR'
			 and length(trim(fecha)) = 10
			 and substr(trim(fecha),3,1) ='/'
			 and substr(trim(fecha),6,1) ='/'
			 then substr(trim(fecha),7,4) || '-' ||
			 	  substr(trim(fecha),4,2) || '-' ||
			 	  substr(trim(fecha),1,2)
		when pais_std = 'CO'
			 and length(trim(fecha)) = 10 
			 and substr(trim(fecha),3,1) ='-'
			 and substr(trim(fecha),6,1) ='-'
			  then substr(trim(fecha),7,4) || '-' ||
			 	   substr(trim(fecha),4,2) || '-' ||
			 	   substr(trim(fecha),1,2)
		when pais_std = 'US'
			 and length(trim(fecha)) = 10 
			 and substr(trim(fecha),3,1) ='/'
			 and substr(trim(fecha),6,1) ='/'
			  then substr(trim(fecha),7,4) || '-' ||
			 	   substr(trim(fecha),1,2) || '-' ||
			 	   substr(trim(fecha),4,2)
		when pais_std in ('MX','PA')
			 and length(trim(fecha)) = 10 
			 and substr(trim(fecha),5,1) ='-'
			 and substr(trim(fecha),8,1) ='-'
			 then trim(fecha)
	end) as fecha_dt
	from normalizado_monedas 
	
),parsear_monto as (
	SELECT *,
	case 
		when moneda_std = 'COP' then trim(replace(replace(trim(monto),'$',''),'.',''))
		when moneda_std = 'CRC' then trim(replace(replace(trim(monto),'₡',''),',',''))
		when moneda_std = 'MXN' then trim(replace(replace(replace(trim(monto),'MX',''),'$',''),',',''))
		when moneda_std = 'USD' then trim(replace(replace(replace(trim(monto),'US',''),'$',''),',',''))
	end as monto_limpio
	from parsear_fecha
),monto_numerico as (
	select *,
	case when monto_limpio is not null 
	     and monto_limpio != ''
	     and monto_limpio not GLOB '*[^0-9.]*'
		 then cast( monto_limpio as real)
	end as monto_local
	from parsear_monto 
),parsear_cantidad as (
	SELECT *,
	case when trim(cantidad) != '' and trim(cantidad) not glob '*[^0-9]*'
     then cast(trim(cantidad) as integer)
end as cantidad_num
from monto_numerico)
,con_tasas as (
	select p.*,t.usd_por_unidad,round(t.usd_por_unidad*monto_local,2) as monto_usd
	from parsear_cantidad p 
	left join tasas t on p.moneda_std = t.moneda
),con_motivo as (
	select *,
	case when pais_std is null then 'pais no reconocido'
		 when moneda_std is null and trim(moneda) not in('$','') then 'moneda no reconocida'
		 when moneda_std is null and trim(moneda) in ('$','') then 'moneda no determinable'
		 when fecha_dt is null and trim(fecha) = '' then 'fecha faltante'
		 when fecha_dt is null and trim(fecha) != '' then 'fecha no interpretable'
		 when monto_local is null and (trim(monto_limpio) ='' or trim(monto_limpio) = 'N/A') then 'monto faltante'
		 when monto_local is null and trim(monto) !='' then 'monto no interpretable'
	     when cantidad_num is null or (cantidad_num <= 0) then 'cantidad inválida'
	     when monto_usd > 5000 then 'monto atípico'
	     end as motivo
	from con_tasas
)select *
from con_motivo;


create table ventas_limpias_elt as 
SELECT
    venta_id,
    fecha_dt AS fecha,
    pais_std AS pais,
    producto,
    categoria,
    cantidad_num AS cantidad,
    moneda_std AS moneda,
    monto_local,
    usd_por_unidad AS tasa_usd,
    monto_usd
FROM ventas_procesadas_elt
WHERE motivo IS NULL;


create table cuarentena_elt as 
SELECT
    venta_id,
    fecha,
    pais,
    producto,
    categoria,
    cantidad,
    monto,
    moneda,
    motivo
FROM ventas_procesadas_elt
WHERE motivo IS NOT NULL;

create table ventas_diarias_elt as 
select 
	fecha,
	pais,
	count(venta_id) as n_ventas,
	round(sum(monto_usd),2) as total_usd
from ventas_limpias_elt 
group by fecha,pais;


commit;
