from pathlib import Path
import runpy
import unittest


moves = runpy.run_path(str(Path(__file__).resolve().parents[1] / "domain-state-moves.py"))["moves"]


class DomainStateMovesTest(unittest.TestCase):
    def test_network_moves_separate_hub_and_spoke(self):
        self.assertEqual(moves("network", [
            {"module": 'module.network["hubs/westeurope/shared"].module.network'},
            {"module": 'module.network["spokes/westeurope/shared"]'},
            {"type": "azurerm_virtual_network_peering", "name": "spoke_to_hub",
             "instances": [{"index_key": "spokes/westeurope/shared"}]},
            {"type": "azurerm_subnet_route_table_association", "name": "spoke_firewall",
             "instances": [{"index_key": "spokes/westeurope/shared/storage_pe"}]},
        ]), {
            'module.network["hubs/westeurope/shared"]': 'module.hubs["westeurope.shared"]',
            'module.network["spokes/westeurope/shared"]': 'module.spokes["westeurope.shared"]',
            'azurerm_virtual_network_peering.spoke_to_hub["spokes/westeurope/shared"]':
                'azurerm_virtual_network_peering.spoke_to_hub["westeurope.shared"]',
            'azurerm_subnet_route_table_association.spoke_firewall["spokes/westeurope/shared/storage_pe"]':
                'azurerm_subnet_route_table_association.spoke_firewall["westeurope.shared/storage_pe"]',
        })

    def test_workload_moves_and_existing_new_addresses(self):
        self.assertEqual(moves("avd", [
            {"module": 'module.hostpool["westeurope/pool-finance"]'},
            {"module": 'module.hostpools["westeurope.pool-existing"]'},
        ]), {
            'module.hostpool["westeurope/pool-finance"]': 'module.hostpools["westeurope.pool-finance"]',
        })
        self.assertEqual(moves("w365", [
            {"module": 'module.policy["northeurope/policy-standard"]'},
        ]), {
            'module.policy["northeurope/policy-standard"]': 'module.policies["northeurope.policy-standard"]',
        })
