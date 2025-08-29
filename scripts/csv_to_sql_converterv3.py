import csv
import re
import os
import tempfile
from typing import Dict, List, Tuple, Optional
from nicegui import ui, app
import sqlparse
from sqlparse.sql import Statement, Token
from sqlparse.tokens import Keyword, Name
import plotly.graph_objects as go
from plotly.subplots import make_subplots

class CSVToSQLConverter:
    def __init__(self):
        self.table_name = ""
        self.columns = []
        self.column_types = {}
        self.csv_data = []
        self.sql_output = ""
        self.quality_metrics = {}
        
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
    
    def analyze_data_quality(self, csv_content: str) -> Dict[str, float]:
        """Analyze data quality across 5 dimensions"""
        try:
            csv_reader = csv.reader(csv_content.splitlines())
            rows = list(csv_reader)
            
            if not rows:
                return {}
            
            headers = rows[0]
            data_rows = rows[1:]
            total_cells = len(data_rows) * len(headers)
            
            if total_cells == 0:
                return {}
            
            # 1. Completeness - percentage of non-empty cells
            empty_cells = 0
            for row in data_rows:
                for cell in row:
                    if not cell or cell.strip() == '':
                        empty_cells += 1
            
            completeness = ((total_cells - empty_cells) / total_cells) * 100
            
            # 2. Consistency - percentage of cells with consistent data types per column
            consistent_cells = 0
            for col_idx in range(len(headers)):
                column_data = [row[col_idx] for row in data_rows if col_idx < len(row)]
                if column_data:
                    # Check if all non-empty values have consistent type
                    non_empty_data = [cell for cell in column_data if cell and cell.strip()]
                    if non_empty_data:
                        first_type = self._get_data_type(non_empty_data[0])
                        consistent_in_column = sum(1 for cell in non_empty_data if self._get_data_type(cell) == first_type)
                        consistent_cells += consistent_in_column
            
            consistency = (consistent_cells / (total_cells - empty_cells)) * 100 if (total_cells - empty_cells) > 0 else 100
            
            # 3. Uniqueness - percentage of unique values across all data
            all_values = []
            for row in data_rows:
                for cell in row:
                    if cell and cell.strip():
                        all_values.append(cell.strip())
            
            unique_values = len(set(all_values))
            total_values = len(all_values)
            uniqueness = (unique_values / total_values) * 100 if total_values > 0 else 100
            
            # 4. Accuracy - percentage of values that match expected patterns
            accurate_cells = 0
            for col_idx in range(len(headers)):
                col_name = headers[col_idx] if col_idx < len(headers) else f"col_{col_idx}"
                col_type = self.column_types.get(col_name, 'VARCHAR')
                
                for row in data_rows:
                    if col_idx < len(row) and row[col_idx] and row[col_idx].strip():
                        if self._is_accurate_value(row[col_idx], col_type):
                            accurate_cells += 1
            
            accuracy = (accurate_cells / (total_cells - empty_cells)) * 100 if (total_cells - empty_cells) > 0 else 100
            
            # 5. Integrity - percentage of rows with all required fields filled
            complete_rows = 0
            for row in data_rows:
                if all(cell and cell.strip() for cell in row):
                    complete_rows += 1
            
            integrity = (complete_rows / len(data_rows)) * 100 if data_rows else 100
            
            return {
                'completeness': round(completeness, 1),
                'consistency': round(consistency, 1),
                'uniqueness': round(uniqueness, 1),
                'accuracy': round(accuracy, 1),
                'integrity': round(integrity, 1)
            }
            
        except Exception as e:
            print(f"Error analyzing data quality: {e}")
            return {}
    
    def _get_data_type(self, value: str) -> str:
        """Determine the data type of a value"""
        value = value.strip()
        try:
            int(value)
            return 'integer'
        except ValueError:
            try:
                float(value)
                return 'float'
            except ValueError:
                return 'string'
    
    def _is_accurate_value(self, value: str, expected_type: str) -> bool:
        """Check if value matches expected SQL type"""
        value = value.strip()
        if not value:
            return True
        
        if self.is_numeric_type(expected_type):
            try:
                float(value)
                return True
            except ValueError:
                return False
        return True

# Global converter instance
converter = CSVToSQLConverter()

# File storage
uploaded_files = {}

async def handle_sql_upload(e):
    """Handle SQL file upload"""
    if e.content:
        uploaded_files['sql'] = e.content.read().decode('utf-8')
        sql_status.text = f"✓ Arquivo SQL carregado: {e.name}"
        sql_status.style('color: #10b981')
        check_ready_to_process()

async def handle_csv_upload(e):
    """Handle CSV file upload"""
    if e.content:
        uploaded_files['csv'] = e.content.read().decode('utf-8')
        csv_status.text = f"✓ Arquivo CSV carregado: {e.name}"
        csv_status.style('color: #10b981')
        check_ready_to_process()

def check_ready_to_process():
    """Check if both files are uploaded and enable process button"""
    if 'sql' in uploaded_files and 'csv' in uploaded_files:
        process_btn.enable()
        process_btn.style('background-color: #6366f1; color: white')

async def process_files():
    """Process the uploaded files"""
    try:
        # Show loading
        loading_bar.visible = True
        loading_bar.value = 0.1
        process_status.text = "Processando arquivos..."
        process_status.style('color: #f59e0b')
        
        # Parse SQL file
        loading_bar.value = 0.3
        if not converter.parse_create_table(uploaded_files['sql']):
            raise Exception("Erro ao analisar o arquivo SQL CREATE TABLE")
        
        # Process CSV
        loading_bar.value = 0.6
        if not converter.process_csv(uploaded_files['csv']):
            raise Exception("Erro ao processar o arquivo CSV")
        
        loading_bar.value = 0.8
        process_status.text = "Analisando qualidade dos dados..."
        converter.quality_metrics = converter.analyze_data_quality(uploaded_files['csv'])
        
        # Complete
        loading_bar.value = 1.0
        process_status.text = f"✓ Processamento concluído! {len(converter.sql_output.splitlines())} instruções INSERT geradas."
        process_status.style('color: #10b981')
        
        download_section.visible = True
        if converter.quality_metrics:
            quality_section.visible = True
            create_quality_charts()
        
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

def create_quality_charts():
    """Create doughnut charts for data quality metrics"""
    quality_container.clear()
    
    with quality_container:
        ui.label('Análise de Qualidade dos Dados').classes('text-2xl font-bold text-center mb-6 text-indigo-400')
        
        with ui.row().classes('w-full gap-4 justify-center flex-wrap'):
            metrics = [
                ('completeness', 'Completude', '#10b981'),
                ('consistency', 'Consistência', '#3b82f6'),
                ('uniqueness', 'Unicidade', '#8b5cf6'),
                ('accuracy', 'Acurácia', '#f59e0b'),
                ('integrity', 'Integridade', '#ef4444')
            ]
            
            for metric_key, metric_name, color in metrics:
                value = converter.quality_metrics.get(metric_key, 0)
                
                # Create doughnut chart
                fig = go.Figure(data=[go.Pie(
                    labels=['Conforme', 'Não Conforme'],
                    values=[value, 100 - value],
                    hole=0.6,
                    marker_colors=[color, '#374151'],
                    textinfo='none',
                    hovertemplate='<b>%{label}</b><br>%{value:.1f}%<extra></extra>',
                    showlegend=False
                )])
                
                # Add percentage text in center
                fig.add_annotation(
                    text=f"<b>{value}%</b>",
                    x=0.5, y=0.5,
                    font_size=24,
                    font_color=color,
                    showarrow=False
                )
                
                fig.update_layout(
                    title=dict(
                        text=f"<b>{metric_name}</b>",
                        x=0.5,
                        font=dict(size=16, color='#e2e8f0')
                    ),
                    paper_bgcolor='rgba(0,0,0,0)',
                    plot_bgcolor='rgba(0,0,0,0)',
                    margin=dict(t=50, b=20, l=20, r=20),
                    height=250,
                    width=250
                )
            
                with ui.card().classes('p-4 bg-slate-800 border border-slate-700 shadow-xl'):
                    ui.plotly(fig).classes('w-full')

# Set up dark theme with modern colors
ui.colors(primary='#6366f1', secondary='#1e293b', accent='#06b6d4', 
          positive='#10b981', negative='#ef4444', info='#3b82f6', warning='#f59e0b')

# Main UI
with ui.column().classes('w-full max-w-6xl mx-auto p-8 gap-8 min-h-screen flex justify-center items-start'):
    ui.label('Conversor CSV para SQL INSERT').classes('text-4xl font-bold text-center mb-4 text-indigo-400 w-full')
    
    with ui.card().classes('w-full bg-slate-800 border border-indigo-600 shadow-xl items-center'):
        ui.label('Instruções').classes('text-2xl font-semibold text-center mb-4 text-indigo-300')
        with ui.column().classes('gap-2 items-center'):
            ui.label('1. Faça upload do arquivo SQL contendo a instrução CREATE TABLE').classes('text-slate-300')
            ui.label('2. Faça upload do arquivo CSV com os dados da tabela').classes('text-slate-300')
            ui.label('3. Clique em "Processar" para gerar as instruções INSERT').classes('text-slate-300')
            ui.label('4. Baixe o arquivo SQL gerado').classes('text-slate-300')
    
    with ui.row().classes('w-full gap-6'):
        # SQL file upload - equal flex sizing
        with ui.card().classes('flex-1 p-6 bg-slate-800 border border-slate-700 shadow-xl hover:border-indigo-500 transition-colors items-center'):
            ui.label('Arquivo SQL (CREATE TABLE)').classes('text-xl font-semibold mb-4 text-indigo-300 text-center')
            with ui.column().classes('items-center w-full'):
                ui.upload(on_upload=handle_sql_upload, 
                         max_file_size=10_000_000).classes('w-full border-2 border-dashed border-slate-600 rounded-lg p-4 hover:border-indigo-400 transition-colors').props('color=primary accept=.sql,.txt')
                sql_status = ui.label('Nenhum arquivo selecionado').classes('text-sm text-slate-400 mt-3 text-center')
        
        # CSV file upload - equal flex sizing
        with ui.card().classes('flex-1 p-6 bg-slate-800 border border-slate-700 shadow-xl hover:border-indigo-500 transition-colors items-center'):
            ui.label('Arquivo CSV (Dados)').classes('text-xl font-semibold mb-4 text-indigo-300 text-center')
            with ui.column().classes('items-center w-full'):
                ui.upload(on_upload=handle_csv_upload, 
                         max_file_size=10_000_000).classes('w-full border-2 border-dashed border-slate-600 rounded-lg p-4 hover:border-indigo-400 transition-colors').props('color=primary accept=.csv,.txt')
                csv_status = ui.label('Nenhum arquivo selecionado').classes('text-sm text-slate-400 mt-3 text-center')
    
    with ui.card().classes('w-full p-6 bg-slate-800 border border-indigo-600 shadow-xl items-center'):
        ui.label('Processamento').classes('text-2xl font-semibold mb-4 text-indigo-300 text-center')
        
        with ui.column().classes('items-center w-full'):
            process_btn = ui.button('Processar Arquivos', on_click=process_files).classes('mb-4 px-8 py-3 text-sm font-semibold rounded-lg transition-all hover:scale-105')
            process_btn.disable()
            process_btn.style('background-color: #64748b; color: white')
            
            loading_bar = ui.linear_progress(value=0).classes('w-full mb-3 h-2 rounded-full')
            loading_bar.visible = False
            loading_bar.style('background-color: #334155')
            
            process_status = ui.label('Aguardando arquivos...').classes('text-sm text-slate-400 text-center')
    
    download_section = ui.card().classes('w-full p-6 bg-slate-800 border border-indigo-600 shadow-xl items-center')
    download_section.visible = False
    
    with download_section:
        ui.label('Download').classes('text-2xl font-semibold mb-4 text-indigo-300 text-center')
        with ui.column().classes('items-center'):
            ui.label('Arquivo SQL gerado com sucesso!').classes('text-slate-300 mb-4 text-center')
            download_btn = ui.button('Baixar Arquivo SQL', on_click=download_sql).classes('bg-green-600 hover:bg-green-700 px-8 py-3 text-sm font-semibold rounded-lg transition-all hover:scale-105')

    quality_section = ui.card().classes('w-full p-6 bg-slate-800 border border-indigo-600 shadow-xl')
    # quality_section.visible = False
    
    with quality_section:
        quality_container = ui.column().classes('w-full items-center')

# Set dark theme
ui.dark_mode().enable()

if __name__ in {"__main__", "__mp_main__"}:
    ui.run(title='CSV to SQL Converter', dark=True, port=8080)
