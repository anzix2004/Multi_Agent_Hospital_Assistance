import os
import mysql.connector

user = os.environ.get("DB_USER", "root")
password = os.environ.get("DB_PASSWORD", "")
database = os.environ.get("DB_NAME", "stroke")
host = os.environ.get("DB_HOST", "localhost")
port = int(os.environ.get("DB_PORT", "3306"))


def get_con():
	return mysql.connector.connect(user=user, password=password, host=host, database=database, port=port, autocommit=True)

def select(q):
	con = get_con()
	cur = con.cursor(dictionary=True)
	cur.execute(q)
	result = cur.fetchall()
	cur.close()
	con.close()
	return result

def insert(q):
	con = get_con()
	cur = con.cursor(dictionary=True)
	cur.execute(q)
	con.commit()
	result = cur.lastrowid
	cur.close()
	con.close()
	return result

def update(q):
	con = get_con()
	cur = con.cursor(dictionary=True)
	cur.execute(q)
	con.commit()
	res = cur.rowcount
	cur.close()
	con.close()
	return res

def delete(q):
	con = get_con()
	cur = con.cursor(dictionary=True)
	cur.execute(q)
	con.commit()
	result = cur.rowcount
	cur.close()
	con.close()
	return result