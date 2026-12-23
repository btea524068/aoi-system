# v4.4.1：點位表 CSV「對象」獨立一欄
import sys,os,json,tempfile
sys.path.insert(0,os.environ.get("DAQ4",os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","程式碼","daq4")))
import core, plcnet
ok=0
def check(c,m):
    global ok
    if not c: print("FAIL",m); sys.exit(1)
    ok+=1; print("  OK",m)
T=[{"device":"D100","name":"車速","type":"float32","decimals":1},{"device":"D102","name":"範例溫度","type":"float32","decimals":2},{"device":"glue:D62","name":"123","type":"float32","decimals":2}]
b=core.tags_to_csv(T); L=b.decode("utf-8-sig").splitlines()
check(L==["對象,軟元件,名稱,格式,小數位數","AOI,D100,車速,float32,1","AOI,D102,範例溫度,float32,2","glue,D62,123,float32,2"],"匯出跟阿量的圖一樣")
check(core.parse_tags_csv(b)==(T,[]),"匯出再匯入完全一樣")
check(core.parse_tags_csv("軟元件,名稱,格式,小數位數\r\nD100,車速,float32,1\r\nglue:D62,123,float32,2\r\n".encode("cp950"))==([T[0],T[2]],[]),"舊格式 glue:D62 也能匯入")
check(core.parse_tags_csv("名稱,對象,軟元件\r\n甲,GLUE,d62\r\n乙,糊箱機,d64\r\n丙,,d8\r\n".encode())[0]==[{"device":x,"name":n,"type":"float32","decimals":2} for x,n in (("glue:D62","甲"),("glue:D64","乙"),("D8","丙"))],"欄位換順序、少幾欄、大小寫、填中文名稱、對象空白＝AOI")
t,e=core.parse_tags_csv("對象,軟元件,名稱\r\nabc,D1,x\r\nAOI,D2,y\r\n".encode())
check(len(t)==1 and len(e)==1 and "abc" in e[0],"對象打錯：那一列不匯入並說明 %s"%e)
check(core.parse_tags_csv("AOI,D1,x,int16,0\r\nglue,D2,y,int16,0\r\n".encode())[0][1]["device"]=="glue:D2","沒有標題列也能讀")
cfg=core.default_config(); cfg["tags"]=core.parse_tags_csv(b)[0]
c=core.CompiledConfig(cfg)
check(True,"匯入的點位設定可以套用")
print("全部通過：%d 項"%ok)
