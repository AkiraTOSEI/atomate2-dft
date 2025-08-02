#!/usr/bin/env python3

import pandas as pd
import json
import re
import fcntl
import tempfile
import os
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from collections import defaultdict
from datetime import datetime

from pymatgen.core import Structure, Composition
from pymatgen.entries.computed_entries import ComputedEntry
from pymatgen.analysis.phase_diagram import PhaseDiagram, PDPlotter
from tqdm import tqdm
import matplotlib.pyplot as plt


def load_material_ids(csv_path: str) -> List[str]:
    """Load material IDs from CSV file."""
    df = pd.read_csv(csv_path)
    return df['mp_id'].tolist()


def load_dft_database(json_path: str) -> Dict[str, float]:
    """Load DFT database and create material_id -> total_Energy mapping."""
    with open(json_path, 'r') as f:
        data = json.load(f)
    
    energy_dict = {}
    for material_id, entry in data.items():
        energy_dict[material_id] = entry['total_Energy']
    
    return energy_dict


def get_chemical_system(elements) -> str:
    """Get chemical system string from elements (e.g., 'Li-O')."""
    symbols = sorted([elem.symbol for elem in elements])
    return "-".join(symbols)


def match_structures_and_energies(material_ids: List[str], 
                                energy_dict: Dict[str, float],
                                structure_dir: str) -> List[Tuple[str, Structure, float]]:
    """Match structures with energies for valid entries."""
    valid_entries = []
    skipped_no_energy = 0
    skipped_no_structure = 0
    
    for material_id in tqdm(material_ids, desc="Processing materials"):
        # Check if energy exists
        if material_id not in energy_dict:
            skipped_no_energy += 1
            continue
        
        # Check if structure file exists - try different naming patterns
        structure_path = Path(structure_dir) / f"{material_id}_dft_relaxed.vasp"
        if not structure_path.exists():
            # Try alternative naming pattern
            structure_path = Path(structure_dir) / f"{material_id}.vasp"
            if not structure_path.exists():
                skipped_no_structure += 1
                continue
        
        try:
            structure = Structure.from_file(str(structure_path))
            total_energy = energy_dict[material_id]
            valid_entries.append((material_id, structure, total_energy))
        except Exception as e:
            print(f"Error reading structure for {material_id}: {e}")
            skipped_no_structure += 1
    
    print(f"Found {len(valid_entries)} valid entries")
    print(f"Skipped {skipped_no_energy} entries without energy data")
    print(f"Skipped {skipped_no_structure} entries without structure files")
    
    return valid_entries


def group_by_chemical_system(entries: List[Tuple[str, Structure, float]]) -> Dict[str, List[Tuple[str, Structure, float]]]:
    """Group entries by their chemical system."""
    system_groups = defaultdict(list)
    
    for material_id, structure, energy in entries:
        chem_sys = get_chemical_system(structure.composition.elements)
        system_groups[chem_sys].append((material_id, structure, energy))
    
    return dict(system_groups)


def build_phase_diagrams(system_groups: Dict[str, List[Tuple[str, Structure, float]]]) -> Dict[str, PhaseDiagram]:
    """Build phase diagrams for each chemical system."""
    phase_diagrams = {}
    
    # Create a comprehensive entry list including all relevant compositions
    all_entries_by_composition = {}
    
    # First pass: collect all entries by composition
    for chem_sys, entries in system_groups.items():
        for material_id, structure, energy in entries:
            comp_str = structure.composition.reduced_formula
            if comp_str not in all_entries_by_composition:
                all_entries_by_composition[comp_str] = []
            all_entries_by_composition[comp_str].append((material_id, structure, energy))
    
    # Keep only the most stable entry for each composition
    stable_entries = {}
    for comp_str, entries in all_entries_by_composition.items():
        most_stable = min(entries, key=lambda x: x[2])  # minimum energy
        stable_entries[comp_str] = most_stable
    
    # Build phase diagrams for each system, including relevant terminal entries
    for chem_sys, entries in system_groups.items():
        if len(entries) < 1:
            print(f"Skipping {chem_sys}: insufficient entries")
            continue
        
        # Get the elements in this chemical system
        elements_in_system = set()
        for material_id, structure, energy in entries:
            elements_in_system.update([elem.symbol for elem in structure.composition.elements])
        
        # Create ComputedEntry objects for this system
        pd_entries = []
        unique_compositions = set()
        
        # Add entries from this system
        for material_id, structure, energy in entries:
            comp_str = structure.composition.reduced_formula
            if comp_str not in unique_compositions:
                pd_entry = ComputedEntry(composition=structure.composition, energy=energy)
                pd_entries.append(pd_entry)
                unique_compositions.add(comp_str)
        
        # Add terminal entries (pure elements) if available
        for comp_str, (material_id, structure, energy) in stable_entries.items():
            # Check if this is a pure element that's part of this system
            elem_symbols = [elem.symbol for elem in structure.composition.elements]
            if (len(elem_symbols) == 1 and 
                elem_symbols[0] in elements_in_system and 
                comp_str not in unique_compositions):
                pd_entry = ComputedEntry(composition=structure.composition, energy=energy)
                pd_entries.append(pd_entry)
                unique_compositions.add(comp_str)
                print(f"  Added terminal entry {comp_str} to {chem_sys} system")
        
        # Build phase diagram
        try:
            phase_diagram = PhaseDiagram(pd_entries)
            phase_diagrams[chem_sys] = phase_diagram
            print(f"Built phase diagram for {chem_sys} with {len(pd_entries)} unique compositions")
            print(f"  Compositions: {sorted([e.composition.reduced_formula for e in pd_entries])}")
        except Exception as e:
            print(f"Error building phase diagram for {chem_sys}: {e}")
            print(f"  Available compositions: {[e.composition.reduced_formula for e in pd_entries]}")
    
    return phase_diagrams


def compute_e_above_hull(entries: List[Tuple[str, Structure, float]], 
                        phase_diagrams: Dict[str, PhaseDiagram]) -> List[Dict]:
    """Compute E_above_hull for target subset (non mp- and non agm IDs)."""
    results = []
    
    for material_id, structure, energy in tqdm(entries, desc="Computing E_above_hull"):
        # Filter for target subset: not starting with "mp-" or "agm"
        if material_id.startswith("mp-") or material_id.startswith("agm"):
            continue
        
        chem_sys = get_chemical_system(structure.composition.elements)
        
        if chem_sys not in phase_diagrams:
            print(f"No phase diagram available for {chem_sys} (material: {material_id})")
            continue
        
        # Create ComputedEntry for this structure
        pd_entry = ComputedEntry(composition=structure.composition, energy=energy)
        
        # Get E_above_hull
        try:
            phase_diagram = phase_diagrams[chem_sys]
            e_above_hull = phase_diagram.get_e_above_hull(pd_entry)
            
            result = {
                'material_id': material_id,
                'formula': structure.composition.reduced_formula,
                'chem_sys': chem_sys,
                'nsites': len(structure),
                'total_energy_eV': energy,
                'e_above_hull_eV_per_atom': e_above_hull
            }
            results.append(result)
            
        except Exception as e:
            print(f"Error computing E_above_hull for {material_id}: {e}")
    
    return results


def display_e_above_hull(all_entries, phasedgrm, chem_sys, valid_entries_with_ids):
    """各エントリの E_above_hull を表示し、提案材料のみをデータベースに保存します。"""
    data_list = {}
    for entry in all_entries:
        formula = entry.composition.reduced_formula
        if formula not in data_list:
            data_list[formula] =  {'epa': entry.energy_per_atom, 'entry': entry}
        elif data_list[formula]['epa'] > entry.energy_per_atom:
            data_list[formula] =  {'epa': entry.energy_per_atom, 'entry': entry}

    # 辞書をソート
    data_list = dict(sorted(data_list.items(), key=lambda item: item[1]['epa']))
    
    # 提案材料のマッピングを作成（material_id -> formula）
    proposed_materials = {}
    for material_id, structure, energy in valid_entries_with_ids:
        # 提案材料のみ（mp- や agm で始まらない）
        if not material_id.startswith("mp-") and not material_id.startswith("agm"):
            formula = structure.composition.reduced_formula
            if formula not in proposed_materials:
                proposed_materials[formula] = []
            proposed_materials[formula].append(material_id)
    
    # データベース用のリストを作成（提案材料のみ）
    db_data = []
    csv_data = []
    
    for key in data_list:
        entry = data_list[key]['entry']
        ehull = phasedgrm.get_e_above_hull(entry)
        print(f"{key}: E_hull={ehull:.3f} eV")
        
        # CSV用の辞書（全て）
        csv_record = {
            'formula': key,
            'chemical_system': chem_sys,
            'energy_per_atom_eV': float(entry.energy_per_atom),
            'e_above_hull_eV': float(ehull),
            'total_energy_eV': float(entry.energy),
            'nsites': int(len(entry.composition)),
            'is_stable': bool(ehull < 1e-6)
        }
        csv_data.append(csv_record)
        
        # データベース用の辞書（提案材料のみ - 各material_idで個別レコード作成）
        if key in proposed_materials:
            for material_id in proposed_materials[key]:
                db_record = {
                    'formula': key,
                    'chemical_system': chem_sys,
                    'energy_per_atom_eV': float(entry.energy_per_atom),
                    'e_above_hull_eV': float(ehull),
                    'total_energy_eV': float(entry.energy),
                    'nsites': int(len(entry.composition)),
                    'is_stable': bool(ehull < 1e-6),
                    'composition_dict': {k: float(v) for k, v in entry.composition.as_dict().items()},
                    'material_id': material_id  # 個別のmaterial_id
                }
                db_data.append(db_record)
                print(f"  → Added to database: {key} (proposed material: {material_id})")
    
    # CSVファイルに保存（全てのデータ）
    csv_df = pd.DataFrame(csv_data)
    csv_path = "./e_above_hull_analysis.csv"
    csv_df.to_csv(csv_path, index=False)
    print(f"\nSaved E_above_hull analysis to {csv_path}")
    
    # データベースに保存（提案材料のみ）
    if db_data:
        save_to_database(db_data)
        print(f"Saved {len(db_data)} proposed materials to database")
    else:
        print("No proposed materials found for database storage")
    
    return db_data


def save_to_database(db_data: List[Dict]) -> None:
    """JSONファイルデータベースにE_above_hull解析データを保存します。"""
    db_path = Path("../convex_hull_database.json")
    lock_path = Path("../convex_hull_database.json.lock")
    
    # 現在の日時
    current_time = datetime.now().isoformat()
    
    # 新しいデータにタイムスタンプを追加
    new_records = []
    for record in db_data:
        record_with_time = record.copy()
        record_with_time['analysis_date'] = current_time
        record_with_time['record_id'] = f"{record['material_id']}_{record['formula']}_{record['chemical_system']}_{current_time}"
        new_records.append(record_with_time)
    
    # ファイルロックを使用して安全にデータベースを更新
    try:
        # ロックファイルを作成
        with open(lock_path, 'w') as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            
            try:
                # 既存のデータベースを読み込み
                existing_data = []
                if db_path.exists():
                    try:
                        with open(db_path, 'r', encoding='utf-8') as f:
                            existing_data = json.load(f)
                        if not isinstance(existing_data, list):
                            existing_data = []
                    except (json.JSONDecodeError, FileNotFoundError):
                        existing_data = []
                
                # 重複を避けるため、同じmaterial_id+formula+chemical_systemの古いレコードを削除
                filtered_data = []
                new_keys = {(r['material_id'], r['formula'], r['chemical_system']) for r in new_records}
                
                for existing_record in existing_data:
                    key = (existing_record.get('material_id'), existing_record.get('formula'), existing_record.get('chemical_system'))
                    if key not in new_keys:
                        filtered_data.append(existing_record)
                
                # 新しいデータを追加
                combined_data = filtered_data + new_records
                
                # 一時ファイルに書き込み、その後原子的に移動
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', 
                                               dir=db_path.parent, delete=False) as temp_file:
                    json.dump(combined_data, temp_file, indent=2, ensure_ascii=False)
                    temp_file.flush()
                    os.fsync(temp_file.fileno())
                    temp_path = temp_file.name
                
                # 原子的にファイルを移動
                os.replace(temp_path, db_path)
                
                print(f"Saved {len(new_records)} records to JSON database: {db_path}")
                print(f"Database location: {db_path.absolute()}")
                print(f"Total records in database: {len(combined_data)}")
                
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
    
    except Exception as e:
        print(f"Error saving to database: {e}")
        # クリーンアップ：一時ファイルが残っていれば削除
        if 'temp_path' in locals() and os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except:
                pass
    finally:
        # ロックファイルを削除
        if lock_path.exists():
            try:
                lock_path.unlink()
            except:
                pass


def generate_convex_hull_diagrams(phase_diagrams: Dict[str, PhaseDiagram], 
                                 valid_entries: List[Tuple[str, Structure, float]],
                                 output_dir: str = "./poscars/") -> None:
    """Generate convex hull diagram for the largest chemical system only."""
    output_path = Path(output_dir)
    output_path.mkdir(exist_ok=True)
    
    if not phase_diagrams:
        print("No phase diagrams available")
        return
    
    # Find the largest chemical system (most elements)
    largest_system = max(phase_diagrams.keys(), key=lambda x: len(x.split('-')))
    largest_num_elements = len(largest_system.split('-'))
    
    print(f"Largest chemical system: {largest_system} ({largest_num_elements} elements)")
    
    # Only generate diagram for the largest system if it has < 4 elements
    if largest_num_elements < 4:
        phase_diagram = phase_diagrams[largest_system]
        
        # Display E_above_hull for all entries in the largest system
        print(f"\n=== E_above_hull Analysis for {largest_system} System ===")
        display_e_above_hull(phase_diagram.all_entries, phase_diagram, largest_system, valid_entries)
        
        try:
            print(f"\nGenerating convex hull diagram for {largest_system} system...")
            
            # Create PDPlotter with matplotlib backend
            plotter = PDPlotter(phase_diagram, show_unstable=0.1, backend="matplotlib")
            
            # Get the plot
            fig = plotter.get_plot()
            
            # Set title and improve formatting
            plt.title(f"Convex Hull - {largest_system} System", fontsize=14, fontweight='bold')
            plt.tight_layout()
            
            # Save the plot to current directory
            output_file = Path("./phase_diagram.png")
            plt.savefig(output_file, dpi=300, bbox_inches='tight')
            plt.close()
            
            print(f"  Saved diagram to {output_file}")
            
            # Also save a version with more details if it's a binary system
            if largest_num_elements == 2:
                plt.figure(figsize=(10, 6))
                plotter = PDPlotter(phase_diagram, show_unstable=True, backend="matplotlib")
                fig = plotter.get_plot()
                plt.title(f"Convex Hull - {largest_system} System (Detailed)", fontsize=14, fontweight='bold')
                plt.tight_layout()
                
                detailed_output_file = Path("./phase_diagram_detailed.png")
                plt.savefig(detailed_output_file, dpi=300, bbox_inches='tight')
                plt.close()
                
                print(f"  Saved detailed diagram to {detailed_output_file}")
            
        except Exception as e:
            print(f"Error generating diagram for {largest_system}: {e}")
    else:
        print(f"Skipping diagram for {largest_system} (>= 4 elements)")


def main():
    # Configuration
    csv_path = "./poscars/material_summary.csv"
    json_path = "/home/afujii/coding/atomate_dft/data/DFT_result.json"
    structure_dir = "/home/afujii/coding/atomate_dft/data/DFT_relaxed"
    output_path = "./poscars/e_above_hull_results.csv"
    
    print("=== Phase Diagram and Convex Hull Analysis ===")
    
    # Step 1: Load material IDs
    print("\n1. Loading material IDs...")
    material_ids = load_material_ids(csv_path)
    print(f"Loaded {len(material_ids)} material IDs")
    
    # Step 2: Load DFT database
    print("\n2. Loading DFT database...")
    energy_dict = load_dft_database(json_path)
    print(f"Loaded energy data for {len(energy_dict)} materials")
    
    # Step 3: Match structures and energies
    print("\n3. Matching structures and energies...")
    valid_entries = match_structures_and_energies(material_ids, energy_dict, structure_dir)
    
    # Step 4: Group by chemical system and build phase diagrams
    print("\n4. Grouping by chemical system and building phase diagrams...")
    system_groups = group_by_chemical_system(valid_entries)
    print(f"Found {len(system_groups)} unique chemical systems:")
    for chem_sys, entries in system_groups.items():
        print(f"  {chem_sys}: {len(entries)} entries")
    
    phase_diagrams = build_phase_diagrams(system_groups)
    
    # Step 5: Compute E_above_hull for target subset
    print("\n5. Computing E_above_hull for target subset...")
    results = compute_e_above_hull(valid_entries, phase_diagrams)
    print(f"Computed E_above_hull for {len(results)} target materials")
    
    # Step 6: Write results to CSV
    print("\n6. Writing results to CSV...")
    if results:
        df_results = pd.DataFrame(results)
        df_results = df_results.sort_values('e_above_hull_eV_per_atom')
        df_results.to_csv(output_path, index=False)
        print(f"Results written to {output_path}")
        
        # Display summary statistics
        print(f"\n=== Summary Statistics ===")
        print(f"Total target materials evaluated: {len(results)}")
        print(f"Minimum E_above_hull: {df_results['e_above_hull_eV_per_atom'].min():.6f} eV/atom")
        print(f"Maximum E_above_hull: {df_results['e_above_hull_eV_per_atom'].max():.6f} eV/atom")
        print(f"Mean E_above_hull: {df_results['e_above_hull_eV_per_atom'].mean():.6f} eV/atom")
        
        # Show most stable compounds
        print(f"\n=== Most Stable Target Compounds (Top 10) ===")
        print(df_results[['material_id', 'formula', 'chem_sys', 'e_above_hull_eV_per_atom']].head(10).to_string(index=False))
    else:
        print("No results to write.")
    
    # Step 7: Generate convex hull diagrams for systems with < 4 elements
    print("\n7. Generating convex hull diagrams...")
    generate_convex_hull_diagrams(phase_diagrams, valid_entries, "./poscars/")
    
    print("\n=== Analysis Complete ===")


if __name__ == "__main__":
    main()