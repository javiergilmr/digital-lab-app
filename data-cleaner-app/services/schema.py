# Canonical columns of the system.
# The aliases include Spanish and English names: columns are detected in both languages.
SALES_SCHEMA = {
    # Without these columns no analysis is possible
    "required": {
        "date": ["date", "fecha", "day", "createdat", "fecha_venta", "transaction_date"],
        "product": ["product", "producto", "item", "sku", "descripcion", "product_name", "nombre_producto"],
        "quantity": ["quantity", "qty", "cantidad", "units"],
        "price": ["price", "precio", "unit_price", "precio_unitario", "amount", "monto"]
    },
    # If present, they enrich the cleaning and the analysis; if not, everything still works
    "optional": {
        "category": ["category", "categoria", "rubro", "linea", "familia"],
        "store_id": ["store_id", "id_tienda", "tienda_id", "sucursal_id", "codigo_tienda", "tienda", "sucursal", "store"],
        "store_city": ["store_city", "city", "ciudad", "ciudad_tienda", "municipio"],
        "net_sales": ["net_sales", "venta_neta", "ventas_netas", "total_neto", "net_amount"],
        "unit_cost": ["unit_cost", "costo_unitario", "cost", "costo"],
        "total_cost": ["total_cost", "costo_total"],
        "profit": ["profit", "utilidad", "ganancia"]
    },
    "types": {
        "date": "datetime",
        "product": "str",
        "quantity": "int",
        "price": "float",
        "category": "str",
        "store_id": "str",
        "store_city": "str",
        "net_sales": "float",
        "unit_cost": "float",
        "total_cost": "float",
        "profit": "float"
    },
    # English display names; translated with tr() where they are shown
    "labels": {
        "date": "Date",
        "product": "Product",
        "quantity": "Quantity",
        "price": "Unit price",
        "category": "Category",
        "store_id": "Store",
        "store_city": "City",
        "net_sales": "Net sales",
        "unit_cost": "Unit cost",
        "total_cost": "Total cost",
        "profit": "Profit"
    }
}

ALL_FIELDS = {**SALES_SCHEMA["required"], **SALES_SCHEMA["optional"]}
