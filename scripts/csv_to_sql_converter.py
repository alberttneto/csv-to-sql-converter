import csv
import re
import os
import tempfile
from typing import Dict, List, Tuple, Optional
from nicegui import ui, app
import sqlparse
from sqlparse.sql import Statement, Token
from sqlparse.tokens import Keyword, Name

class CSVToSQLConverter:
    def __init__(self):
        self.table_name = ""
        self.columns = []
        self.column_types = {}
        self.csv_data = []
        self.sql_output = ""
        
    def parse_create_table(self, sql_content: str) -> bool:
        """Parse CREATE TABLE statement to extract table name and column information"""
        try:
            # Parse SQL using sqlparse
            parsed = sqlparse.parse(sql_content)

            for statement in parsed:
                if statement.get_type() == 'CREATE':
                    # Extract table name and columns
                    tokens = list(statement.flatten())
                    
                    # Find table name
                    table_found = False
                    for i, token in enumerate(tokens):
                        if token.ttype is Keyword and token.value.upper() == 'TABLE':
                            # Next non-whitespace token should be table name
                            for j in range(i + 1, len(tokens)):
                                if tokens[j].ttype is not sqlparse.tokens.Whitespace:
                                    self.table_name = tokens[j].value.strip('`"[]')
                                    table_found = True
                                    break
                            break
                    
                    if not table_found:
                        return False

                    # Extract column definitions
                    sql_clean = re.sub(r'\s+', ' ', sql_content.strip())

                    # Find the part between parentheses
                    match = re.search(r'CREATE\s+TABLE\s+[`"\[]?(\w+)[`"\]]?\s*\((.*)\)', sql_clean, re.IGNORECASE | re.DOTALL)

                    if match:
                        self.table_name = match.group(1)
                        columns_part = match.group(2)
                        print('name' + self.table_name)
                        print('column' + columns_part)
                        # Split by comma, but be careful with nested parentheses
                        column_defs = []
                        current_def = ""
                        paren_count = 0
                        
                        for char in columns_part:
                            if char == '(':
                                paren_count += 1
                            elif char == ')':
                                paren_count -= 1
                            elif char == ',' and paren_count == 0:
                                column_defs.append(current_def.strip())
                                current_def = ""
                                continue
                            current_def += char
                        
                        if current_def.strip():
                            column_defs.append(current_def.strip())
                        
                        # Parse each column definition
                        for col_def in column_defs:
                            col_def = col_def.strip()
                            if col_def and not any(keyword in col_def.upper() for keyword in ['PRIMARY KEY', 'FOREIGN KEY', 'CONSTRAINT', 'INDEX', 'KEY']):
                                parts = col_def.split()
                                if len(parts) >= 2:
                                    col_name = parts[0].strip('`"[]')
                                    col_type = parts[1].upper()
                                    self.columns.append(col_name)
                                    self.column_types[col_name] = col_type
                    print(self.columns)
                    return len(self.columns) > 0
            
            return False
        except Exception as e:
            print(f"Error parsing CREATE TABLE: {e}")
            return False
    
    def is_numeric_type(self, col_type: str) -> bool:
        """Check if column type is numeric"""
        numeric_types = ['INT', 'INTEGER', 'BIGINT', 'SMALLINT', 'TINYINT', 
                        'DECIMAL', 'NUMERIC', 'FLOAT', 'DOUBLE', 'REAL']
        return any(num_type in col_type.upper() for num_type in numeric_types)
    
    def format_value(self, value: str, col_type: str) -> str:
        """Format value according to column type"""
        if not value or value.strip() == '':
            return 'NULL'
        
        value = value.strip()
        
        if self.is_numeric_type(col_type):
            # For numeric types, don't use quotes
            try:
                # Validate it's a number
                float(value)
                return value
            except ValueError:
                return 'NULL'
        else:
            # For string types, escape single quotes and wrap in quotes
            escaped_value = value.replace("'", "''")
            return f"'{escaped_value}'"
    
    def process_csv(self, csv_content: str) -> bool:
        """Process CSV content and generate INSERT statements"""
        try:
            csv_reader = csv.reader(csv_content.splitlines())
            rows = list(csv_reader)
            
            if not rows:
                return False
            
            # Assume first row contains headers
            csv_headers = [header.strip() for header in rows[0]]
            data_rows = rows[1:]
            
            # Generate INSERT statements
            insert_statements = []
            
            for row in data_rows:
                if len(row) != len(csv_headers):
                    continue  # Skip malformed rows
                
                # Map CSV data to table columns
                values = []
                for i, col_name in enumerate(self.columns):
                    if i < len(row):
                        formatted_value = self.format_value(row[i], self.column_types.get(col_name, 'VARCHAR'))
                        values.append(formatted_value)
                    else:
                        values.append('NULL')
                
                # Generate INSERT statement
                columns_str = ', '.join(self.columns)
                values_str = ', '.join(values)
                insert_stmt = f"INSERT INTO {self.table_name} ({columns_str}) VALUES ({values_str});"
                insert_statements.append(insert_stmt)
            
            self.sql_output = '\n'.join(insert_statements)
            return True
            
        except Exception as e:
            print(f"Error processing CSV: {e}")
            return False

# Global converter instance
converter = CSVToSQLConverter()

# File storage
uploaded_files = {}

async def handle_sql_upload(e):
    """Handle SQL file upload"""
    if e.content:
        uploaded_files['sql'] = e.content.read().decode('utf-8')
        sql_status.text = f"✓ Arquivo SQL carregado: {e.name}"
        sql_status.style('color: #4ade80')
        check_ready_to_process()

async def handle_csv_upload(e):
    """Handle CSV file upload"""
    if e.content:
        uploaded_files['csv'] = e.content.read().decode('utf-8')
        csv_status.text = f"✓ Arquivo CSV carregado: {e.name}"
        csv_status.style('color: #4ade80')
        check_ready_to_process()

def check_ready_to_process():
    """Check if both files are uploaded and enable process button"""
    if 'sql' in uploaded_files and 'csv' in uploaded_files:
        process_btn.enable()
        process_btn.style('background-color: #3b82f6')

async def process_files():
    """Process the uploaded files"""
    try:
        # Show loading
        loading_bar.visible = True
        loading_bar.value = 0.1
        process_status.text = "Processando arquivos..."
        process_status.style('color: #fbbf24')
        
        # Parse SQL file
        loading_bar.value = 0.3
        if not converter.parse_create_table(uploaded_files['sql']):
            raise Exception("Erro ao analisar o arquivo SQL CREATE TABLE")
        
        # Process CSV
        loading_bar.value = 0.6
        if not converter.process_csv(uploaded_files['csv']):
            raise Exception("Erro ao processar o arquivo CSV")
        
        # Complete
        loading_bar.value = 1.0
        process_status.text = f"✓ Processamento concluído! {len(converter.sql_output.splitlines())} instruções INSERT geradas."
        process_status.style('color: #4ade80')
        
        # Enable download
        download_btn.visible = True
        download_btn.enable()
        
    except Exception as e:
        loading_bar.visible = False
        process_status.text = f"✗ Erro: {str(e)}"
        process_status.style('color: #ef4444')

def download_sql():
    """Generate download for SQL file"""
    if converter.sql_output:
        # Create temporary file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.sql', delete=False) as f:
            f.write(converter.sql_output)
            temp_path = f.name
        
        # Trigger download
        ui.download(temp_path, filename=f"{converter.table_name}_inserts.sql")

# Set up dark theme
ui.colors(primary='#3b82f6', secondary='#1e293b', accent='#06b6d4', 
          positive='#4ade80', negative='#ef4444', info='#3b82f6', warning='#fbbf24')

# Main UI
with ui.column().classes('w-full max-w-4xl mx-auto p-8 gap-6'):
    # Header
    ui.label('Conversor CSV para SQL INSERT').classes('text-3xl font-bold text-center mb-8')
    
    # Description
    with ui.card().classes('p-6 bg-slate-800'):
        ui.label('Instruções:').classes('text-lg font-semibold mb-2')
        ui.label('1. Faça upload do arquivo SQL contendo a instrução CREATE TABLE')
        ui.label('2. Faça upload do arquivo CSV com os dados da tabela')
        ui.label('3. Clique em "Processar" para gerar as instruções INSERT')
        ui.label('4. Baixe o arquivo SQL gerado')
    
    # File uploads
    with ui.row().classes('w-full gap-6'):
        # SQL file upload
        with ui.card().classes('flex-1 p-6 bg-slate-800'):
            ui.label('Arquivo SQL (CREATE TABLE)').classes('text-lg font-semibold mb-4')
            ui.upload(on_upload=handle_sql_upload, 
                     max_file_size=10_000_000).classes('w-full').props('color=primary accept=.sql,.txt')
            sql_status = ui.label('Nenhum arquivo selecionado').classes('text-sm text-gray-400 mt-2')
        
        # CSV file upload  
        with ui.card().classes('flex-1 p-6 bg-slate-800'):
            ui.label('Arquivo CSV (Dados)').classes('text-lg font-semibold mb-4')
            ui.upload(on_upload=handle_csv_upload, 
                     max_file_size=10_000_000).classes('w-full').props('color=primary accept=.csv,.txt')
            csv_status = ui.label('Nenhum arquivo selecionado').classes('text-sm text-gray-400 mt-2')
    
    # Process section
    with ui.card().classes('p-6 bg-slate-800'):
        ui.label('Processamento').classes('text-lg font-semibold mb-4')
        
        process_btn = ui.button('Processar Arquivos', on_click=process_files).classes('mb-4')
        process_btn.disable()
        process_btn.style('background-color: #64748b')
        
        loading_bar = ui.linear_progress(value=0).classes('w-full mb-2')
        loading_bar.visible = False
        
        process_status = ui.label('Aguardando arquivos...').classes('text-sm')
    
    # Download section
    with ui.card().classes('p-6 bg-slate-800'):
        ui.label('Download').classes('text-lg font-semibold mb-4')
        download_btn = ui.button('Baixar Arquivo SQL', on_click=download_sql).classes('bg-green-600')
        download_btn.visible = False

# Set dark theme
ui.dark_mode().enable()

if __name__ in {"__main__", "__mp_main__"}:
    ui.run(title='CSV to SQL Converter', dark=True, port=8080)
