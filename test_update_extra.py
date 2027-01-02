import unittest
from datetime import date
from update_extra import (check_cards,toto_5d,toto_6d,lotto_rows,groups,
                          official_sg_toto,official_sg_sweep,big_sweep,merge_extra,record,row)

TODAY=date(2027,1,3)
def html(lines): return ''.join(f'<div>{v}</div>' for v in lines)

class ExtraTest(unittest.TestCase):
    def test_5d_and_6d_preserve_zeros(self):
        self.assertEqual(toto_5d(['1st','00123','4th','0123','2nd','23456','5th','123','3rd','00001','6th','23'])[1]['numbers'],['23456'])
        self.assertFalse(toto_5d(['1st','00123','4th','9912','2nd','23456','5th','123','3rd','00001','6th','23']))
        six=['1st','001234','2nd','00123* or *01234','3rd','0012** or **1234','4th','001*** or ***234','5th','00**** or ****34']
        self.assertEqual(toto_6d(six)[1]['numbers'],['00123_','_01234'])
        six[3]='00123* or *99999';self.assertFalse(toto_6d(six))
    def test_lotto_range_and_bonus(self):
        vals=['01','02','03','04','05','06','+','07','Jackpot 1','RM 100,000.00','Jackpot 2','RM 50,000.00']
        self.assertEqual(lotto_rows(vals,50,True,2)[0]['bonus'],['07'])
        vals[7]='51';self.assertFalse(lotto_rows(vals,50,True,2))
    def test_group_digits(self):
        vals=['0','1','2','3','+','09','Jackpot 1','RM 100.00','8','7','6','5','+','06','Jackpot 2','RM 200.00']
        result=groups(vals,2,4);self.assertEqual(result[0]['numbers'],['0123']);self.assertEqual(result[1]['bonus'],['06'])
    def test_combined_card_date(self):
        vals=['SportsToto 5D, 6D, Lotto','Date: 02-01-2027 (Sat)','Draw No: 6234/27','5D','1st','00123','4th','0123','2nd','23456','5th','123','3rd','00001','6th','23','6D','1st','001234','2nd','00123* or *01234','3rd','0012** or **1234','4th','001*** or ***234','5th','00**** or ****34','Star Toto 6/50','1','2','3','4','5','6','+','7','Jackpot 1','RM 100.00','Jackpot 2','RM 200.00','Power Toto 6/55','1','2','3','4','5','6','Jackpot','RM 300.00','Supreme Toto 6/58','1','2','3','4','5','6','Jackpot','RM 400.00','Da Ma Cai 3+3D','Date: 02-01-2027']
        found=check_cards(html(vals),TODAY);self.assertEqual({x['product_id'] for x in found},{'toto_5d','toto_6d','toto_650','toto_655','toto_658'})
    def test_sg_toto(self):
        vals=['Fri, 01 Jan 2027','Draw No. 4248','Winning Numbers','1','2','3','4','5','6','Additional Number','7','Group 1 Prize','$10,000','Winning Shares','Prize Group','Share Amount','No. of Winning Shares']
        for i in range(1,8): vals.extend([f'Group {i}','$1,000','10'])
        got=list(official_sg_toto(html(vals),TODAY))[0];self.assertEqual(len(got['rows']),9);self.assertFalse(got['partial'])
    def test_merge_does_not_regress(self):
        p=record('toto_5d',('2027-01-02','1'),[row('first',['12345'])],'source')
        old=record('toto_5d',('2027-01-01','0'),[row('first',['01234'])],'source')
        self.assertEqual(merge_extra([p],[old],TODAY),([p],[]))
        partial=record('toto_5d',('2027-01-02','1'),[row('first',['00001'])],'source',True)
        self.assertEqual(merge_extra([p],[partial],TODAY),([p],[]))

if __name__=='__main__': unittest.main()
